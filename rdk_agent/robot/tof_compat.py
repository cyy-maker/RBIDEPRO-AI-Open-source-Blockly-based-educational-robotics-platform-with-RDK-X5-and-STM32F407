"""V10.2, receive-only STM32 ToF CAN telemetry.

This observer owns a separate raw RX socket. It never sends a CAN frame,
changes CAN interface settings or intercepts the motor-control CAN socket.
The compatibility hook wraps only CanChassis construction and telemetry:
existing LED, PWM, motor, stop and Agent reconnect methods stay untouched.

STM32 firmware contract (verify the actual flashed firmware independently):
  0x130: >HHHBB, left/right/rear mm, valid mask, sequence (100ms)
  0x131: B*8, I2C presence, (init_code, failure_stage)*3, sequence (500ms)
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import wraps
import math
import socket
import struct
import threading
import time
from typing import Any

CAN_ID_TOF_STATUS = 0x130
CAN_ID_TOF_DIAG = 0x131
CAN_SFF_MASK = 0x7FF
CAN_EFF_FLAG = 0x80000000
CAN_RTR_FLAG = 0x40000000
CAN_ERR_FLAG = 0x20000000
CAN_FRAME_FORMAT = '=IB3x8s'
CAN_FRAME_SIZE = struct.calcsize(CAN_FRAME_FORMAT)
MAX_TOF_MM = 8000
STALE_AFTER_SECONDS = 2.0
DIRECTIONS = ('left_distance', 'right_distance', 'rear_distance')


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# 0x130 距离为毫米，按有效位判断后转换为上位机使用的米。
# 0x130 ranges are in millimetres; validate the mask before converting to metres.
def decode_status(payload: bytes) -> dict[str, Any] | None:
    if len(payload) != 8:
        return None
    left, right, rear, mask, sequence = struct.unpack('>HHHBB', payload)
    if mask & ~7:
        return None
    values = {}
    for index, (name, mm) in enumerate(zip(DIRECTIONS, (left, right, rear))):
        values[name] = mm / 1000.0 if mask & (1 << index) and 0 < mm <= MAX_TOF_MM else None
    return {'values': values, 'mask': mask, 'sequence': sequence,
            'mm': {'left_tof_mm': left, 'right_tof_mm': right, 'rear_tof_mm': rear}}


# 诊断帧与距离帧独立；保留各方向的初始化结果与失败阶段。
# Diagnostics are separate from range data; retain per-channel init and failure-stage fields.
def decode_diag(payload: bytes) -> dict[str, Any] | None:
    if len(payload) != 8:
        return None
    # Each index refers to left, right, rear; 0=init success, nonzero=driver failure.
    return {'presence_mask': payload[0], 'init_status': [payload[1], payload[3], payload[5]],
            'fail_stage': [payload[2], payload[4], payload[6]], 'seq': payload[7]}


def decode_can_frame(frame: bytes) -> tuple[int, bytes] | None:
    if len(frame) != CAN_FRAME_SIZE:
        return None
    raw_id, dlc, padded = struct.unpack(CAN_FRAME_FORMAT, frame)
    if raw_id & (CAN_EFF_FLAG | CAN_RTR_FLAG | CAN_ERR_FLAG) or dlc != 8:
        return None
    can_id = raw_id & CAN_SFF_MASK
    if can_id not in (CAN_ID_TOF_STATUS, CAN_ID_TOF_DIAG):
        return None
    return can_id, padded


class CanTofObserver:
    """Thread-safe non-command telemetry tap; testable without any CAN hardware."""
    def __init__(self, interface: str = 'can0', time_source=None):
        self.interface = interface
        self._time = time_source or time.monotonic
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.status_count = 0
        self.diag_count = 0
        self.last_status_time: float | None = None
        self.last_received_at: str | None = None
        self.values: dict[str, float | None] = {name: None for name in DIRECTIONS}
        self.valid_mask = 0
        self.sequence: int | None = None
        self.mm: dict[str, int] = {}
        self.diag: dict[str, Any] | None = None
        self.last_error: str | None = None

    def process(self, can_id: int, payload: bytes) -> bool:
        if can_id == CAN_ID_TOF_DIAG:
            diag = decode_diag(payload)
            if diag is None:
                return False
            with self._lock:
                self.diag = diag
                self.diag_count += 1
            return True
        if can_id != CAN_ID_TOF_STATUS:
            return False
        status = decode_status(payload)
        if status is None:
            return False
        with self._lock:
            self.status_count += 1
            self.last_status_time = self._time()
            self.last_received_at = utc_now()
            self.values = status['values']
            self.valid_mask = status['mask']
            self.sequence = status['sequence']
            self.mm = status['mm']
        return True

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            count = self.status_count
            age = (max(0., self._time() - self.last_status_time)
                   if self.last_status_time is not None else None)
            stale = age is not None and age > STALE_AFTER_SECONDS
            values = {}
            for name, value in self.values.items():
                valid = count > 0 and not stale and value is not None and math.isfinite(value)
                values[name] = {
                    'value': value if valid else None,
                    'source': 'hardware', 'valid': valid, 'stale': stale,
                    'updated_at': self.last_received_at,
                }
            return {'status_count': count, 'diag_count': self.diag_count, 'age': age,
                    'values': values, 'valid_mask': self.valid_mask if not stale else 0,
                    'sequence': self.sequence, 'mm': dict(self.mm),
                    'diag': dict(self.diag) if self.diag is not None else None,
                    'error': self.last_error}

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name='rdk-tof-can-rx', daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            sock = None
            try:
                sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
                # Linux SocketCAN filter listens only to standard data frames 0x130/0x131.
                mask = CAN_SFF_MASK | CAN_EFF_FLAG | CAN_RTR_FLAG
                filters = (struct.pack('=II', CAN_ID_TOF_STATUS, mask) +
                           struct.pack('=II', CAN_ID_TOF_DIAG, mask))
                sock.setsockopt(getattr(socket, 'SOL_CAN_RAW', 101),
                                getattr(socket, 'CAN_RAW_FILTER', 1), filters)
                sock.bind((self.interface,))
                sock.settimeout(.5)
                with self._lock:
                    self.last_error = None
                while not self._stop.is_set():
                    try:
                        frame = sock.recv(CAN_FRAME_SIZE)
                    except socket.timeout:
                        continue
                    decoded = decode_can_frame(frame)
                    if decoded:
                        self.process(*decoded)
            except (OSError, AttributeError) as exc:
                with self._lock:
                    self.last_error = f'{type(exc).__name__}: {exc}'
                # In particular, CAN interface replacement must not affect motor traffic.
                self._stop.wait(2.0)
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)


def enable_tof_observer(chassis_class):
    """Inject receive-only sensor telemetry without replacing motor/LED methods."""
    if getattr(chassis_class, '_v102_tof_enabled', False):
        return chassis_class
    original_init = chassis_class.__init__
    original_telemetry = chassis_class.telemetry

    @wraps(original_init)
    def constructor(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        # Test fake sockets never start a hardware listener.
        if kwargs.get('socket_factory') is not None:
            return
        if not getattr(self, 'can_available', False):
            return
        observer = CanTofObserver(getattr(self, 'can_interface', 'can0'))
        self._v102_tof_observer = observer
        observer.start()

    @wraps(original_telemetry)
    def telemetry(self, *args, **kwargs):
        result = original_telemetry(self, *args, **kwargs)
        observer = getattr(self, '_v102_tof_observer', None)
        if observer is None or not isinstance(result, dict):
            return result
        snapshot = observer.snapshot()
        frame = result.get('sensor_frame')
        if not isinstance(frame, dict) or frame.get('source') != 'hardware':
            frame = {'source': 'hardware', 'values': {}}
        else:
            frame = {**frame, 'values': dict(frame.get('values') or {})}
        # Never replace another working sensor driver before our first real ToF frame.
        if snapshot['status_count'] > 0:
            for name, sample in snapshot['values'].items():
                frame['values'][name] = sample
                result[name] = sample['value']
        frame['updated_at'] = utc_now()
        result['sensor_frame'] = frame
        result['source'] = 'hardware'
        result['tof_can_rx'] = snapshot['status_count']
        result['tof_can_seq'] = snapshot['sequence']
        result['tof_can_age_seconds'] = round(snapshot['age'], 2) if snapshot['age'] is not None else None
        result['tof_can_diag'] = snapshot['diag']
        if snapshot['status_count'] > 0:
            result['tof_valid_mask'] = snapshot['valid_mask']
            # mm fields are for diagnostics only, frame validity is authoritative.
            result.update(snapshot['mm'])
        return result

    chassis_class.__init__ = constructor
    chassis_class.telemetry = telemetry
    chassis_class._v102_tof_enabled = True
    return chassis_class
