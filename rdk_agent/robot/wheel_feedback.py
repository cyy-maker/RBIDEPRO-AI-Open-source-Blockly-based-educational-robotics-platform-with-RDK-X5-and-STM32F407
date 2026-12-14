"""Zero-firmware-change wheel monitor for RBIDEPRO V10.4.

READS ONLY; it never sends CAN frames, queries the motor driver or changes PWM.
Existing 0x200 = four *commanded* PWM values, 0x202 = STOP.
An optional experimental 0x140 encoder frame is disabled by default because
it does not occur in the user's supplied F407 firmware. Enable it ONLY after
observing and independently verifying a matching real frame on the bus.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import wraps
import math
import os
import socket
import struct
import threading
import time
from typing import Any

CAN_ID_PWM = 0x200
CAN_ID_STOP = 0x202
CAN_ID_ENCODER_OPTIONAL = 0x140
CAN_EFF_FLAG = 0x80000000
CAN_RTR_FLAG = 0x40000000
CAN_ERR_FLAG = 0x20000000
CAN_SFF_MASK = 0x7FF
FRAME_FORMAT = '=IB3x8s'
FRAME_SIZE = struct.calcsize(FRAME_FORMAT)
STALE_SECONDS = 0.8
WHEEL_ORDER = ('front_left','front_right','rear_left','rear_right')


def decode(frame: bytes) -> tuple[int, tuple[int,...]] | None:
    if len(frame) != FRAME_SIZE:
        return None
    can_id, dlc, data = struct.unpack(FRAME_FORMAT, frame)
    if can_id & (CAN_EFF_FLAG | CAN_RTR_FLAG | CAN_ERR_FLAG):
        return None
    ident = can_id & CAN_SFF_MASK
    if ident in (CAN_ID_PWM, CAN_ID_ENCODER_OPTIONAL) and dlc == 8:
        return ident, struct.unpack('>hhhh',data)
    if ident == CAN_ID_STOP and dlc == 0:
        return ident, (0,0,0,0)
    return None


def _positive_env(name: str) -> float | None:
    val = os.getenv(name,'').strip()
    try: n=float(val)
    except ValueError: return None
    return n if math.isfinite(n) and n>0 else None


def _encoder_enabled() -> bool:
    return os.getenv('WHEEL_ENABLE_VERIFIED_ENCODER_140','').strip() == '1'


def fk_rpm(rpm: list[float], radius: float, half_length: float, half_width: float) -> dict[str,float]:
    """Inverse of this project's CanChassis._mix_wheels, +Y=left, +yaw=CCW.

    Original mix: [vx+vy-wz, vx-vy+wz, vx-vy-wz, vx+vy+wz]
    Rotation factor uses (half_length+half_width) in physical units.
    """
    if len(rpm)!=4 or not all(math.isfinite(x) for x in rpm):
        raise ValueError('four finite wheel RPM required')
    if not all(math.isfinite(x) and x>0 for x in [radius,half_length,half_width]):
        raise ValueError('positive wheel geometry required')
    a,b,c,d=[x*(2*math.pi/60.0) for x in rpm]
    vx=radius*(a+b+c+d)/4.0
    vy=radius*(a-b-c+d)/4.0
    wz=radius*(-a+b-c+d)/(4.0*(half_length+half_width))
    return {'vx_mps':round(vx,5),'vy_mps':round(vy,5),
            'wz_radps':round(wz,5),'speed_mps':round(math.hypot(vx,vy),5)}


class WheelObserver:
    def __init__(self, interface='can0', clock=None):
        self.interface=interface
        self.clock=clock or time.monotonic
        self.lock=threading.Lock()
        self.stop_event=threading.Event()
        self.thread=None
        self.last_cmd=None
        self.last_cmd_at=None
        self.last_encoder=None
        self.last_encoder_at=None
        self.command_frames=0
        self.encoder_frames=0
        self.last_error=None

    def process(self, frame: bytes) -> bool:
        result=decode(frame)
        if result is None: return False
        can_id,values=result
        now=self.clock()
        with self.lock:
            if can_id == CAN_ID_ENCODER_OPTIONAL:
                if not _encoder_enabled(): return False
                self.last_encoder=values
                self.last_encoder_at=now
                self.encoder_frames+=1
            else:
                self.last_cmd=values
                self.last_cmd_at=now
                self.command_frames+=1
        return True

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            cmd=self.last_cmd
            cmd_time=self.last_cmd_at
            enc=self.last_encoder
            enc_time=self.last_encoder_at
            command_frames=self.command_frames
            encoder_frames=self.encoder_frames
            error=self.last_error
        now=self.clock()
        age_cmd=None if cmd_time is None else max(0.0,now-cmd_time)
        age_enc=None if enc_time is None else max(0.0,now-enc_time)
        cmd_valid=cmd is not None and age_cmd is not None and age_cmd<=STALE_SECONDS
        enc_valid=enc is not None and age_enc is not None and age_enc<=STALE_SECONDS and _encoder_enabled()
        result: dict[str,Any]={
            'source':'can_passive_no_firmware',
            'status': 'no_frames' if command_frames==0 and encoder_frames==0 else 'stale',
            'valid':False, 'counts_20ms':[None]*4, 'rpm':[None]*4, 'fk':None,
            'rx_count':encoder_frames, 'updated_at':None,'age_seconds':round(age_enc,2) if age_enc is not None else None,
            'command_pwm':list(cmd) if cmd_valid else [None]*4,
            'command_rx_count':command_frames,
            'command_age_seconds':round(age_cmd,2) if age_cmd is not None else None,
            'command_rpm_estimate':[None]*4,
            'command_fk_estimate':None,
            'encoder_protocol_verified':_encoder_enabled(),
            'error':error,
        }
        radius=_positive_env('WHEEL_RADIUS_M')
        half_len=_positive_env('WHEEL_HALF_LENGTH_M')
        half_width=_positive_env('WHEEL_HALF_WIDTH_M')
        if cmd_valid:
            result['status']='command_only'
            rpm_at_full=_positive_env('WHEEL_EST_RPM_AT_1000_PWM')
            if rpm_at_full is not None:
                rpm=[round(x*rpm_at_full/1000.0,3) for x in cmd]
                result['command_rpm_estimate']=rpm
                if all(x is not None for x in [radius,half_len,half_width]):
                    result['command_fk_estimate']=fk_rpm(rpm,radius,half_len,half_width)
        if enc_valid:
            result['counts_20ms']=list(enc)
            counts_per_rev=_positive_env('WHEEL_ENCODER_COUNTS_PER_REV')
            result['status']='encoder_unscaled'
            if counts_per_rev is not None:
                rpm=[round(x*60.0/(counts_per_rev*0.020),3) for x in enc]
                result['rpm']=rpm
                result['valid']=True
                result['status']='encoder_rpm'
                if all(x is not None for x in [radius,half_len,half_width]):
                    result['fk']=fk_rpm(rpm,radius,half_len,half_width)
                    result['status']='encoder_fk'
            result['age_seconds']=round(age_enc,2)
            result['updated_at']=datetime.now(timezone.utc).isoformat()
        return result

    def start(self):
        if self.thread is not None and self.thread.is_alive():return
        self.thread=threading.Thread(target=self._run,daemon=True,name='rbide-wheel-readonly-no-flash')
        self.thread.start()

    def _run(self):
        while not self.stop_event.is_set():
            sock=None
            try:
                sock=socket.socket(socket.AF_CAN,socket.SOCK_RAW,socket.CAN_RAW)
                # Never request own-socket messages; passive reading from existing
                # Agent CAN TX receives standard CAN local loopback on other socket.
                mask=CAN_SFF_MASK|CAN_EFF_FLAG|CAN_RTR_FLAG
                filters=b''.join(struct.pack('=II',ident,mask) for ident in
                                  (CAN_ID_PWM,CAN_ID_STOP,CAN_ID_ENCODER_OPTIONAL))
                sock.setsockopt(getattr(socket,'SOL_CAN_RAW',101),
                                getattr(socket,'CAN_RAW_FILTER',1),filters)
                sock.bind((self.interface,))
                sock.settimeout(.5)
                with self.lock:self.last_error=None
                while not self.stop_event.is_set():
                    try:packet=sock.recv(FRAME_SIZE)
                    except socket.timeout:continue
                    self.process(packet)
            except (OSError,AttributeError) as exc:
                with self.lock:self.last_error=f'{type(exc).__name__}: {exc}'
                self.stop_event.wait(2)
            finally:
                if sock is not None:
                    try:sock.close()
                    except OSError:pass

    def close(self):
        self.stop_event.set()
        if self.thread is not None:self.thread.join(timeout=1)


def enable_wheel_observer(chassis_class):
    """Attach passive telemetry only, without modifying motor send methods."""
    if getattr(chassis_class,'_rbide_wheel_noflash_v2',False):return chassis_class
    old_init=chassis_class.__init__
    old_telemetry=chassis_class.telemetry
    @wraps(old_init)
    def constructor(self,*args,**kwargs):
        old_init(self,*args,**kwargs)
        # Do not start background sockets in test doubles or CAN-unavailable mode.
        if kwargs.get('socket_factory') is not None or not getattr(self,'can_available',False):return
        ob=WheelObserver(getattr(self,'can_interface','can0'))
        self._wheel_noflash_observer_v2=ob
        ob.start()
    @wraps(old_telemetry)
    def telemetry(self,*args,**kwargs):
        data=old_telemetry(self,*args,**kwargs)
        if not isinstance(data,dict):return data
        obs=getattr(self,'_wheel_noflash_observer_v2',None)
        if obs is None:
            data['wheel_feedback']={
                'source':'can_passive_no_firmware','status':'no_can', 'valid':False,
                'counts_20ms':[None]*4,'rpm':[None]*4,'fk':None,
                'rx_count':0,'updated_at':None,'age_seconds':None,
                'command_pwm':[None]*4,'command_rx_count':0,'command_age_seconds':None,
                'command_rpm_estimate':[None]*4,'command_fk_estimate':None,
                'encoder_protocol_verified':False,'error':None,
            }
        else:
            data['wheel_feedback']=obs.snapshot()
        return data
    chassis_class.__init__=constructor
    chassis_class.telemetry=telemetry
    chassis_class._rbide_wheel_noflash_v2=True
    return chassis_class
