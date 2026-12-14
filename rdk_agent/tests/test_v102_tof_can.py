import struct
from unittest.mock import MagicMock

from robot.tof_compat import (
    CAN_ID_TOF_DIAG, CAN_ID_TOF_STATUS, CanTofObserver,
    decode_can_frame, decode_diag, decode_status, enable_tof_observer,
)
from robot.can_chassis import CanChassis


def test_status_big_endian_mm_mask_and_sequence():
    payload = struct.pack('>HHHBB', 420, 1250, 775, 0b101, 37)
    value = decode_status(payload)
    assert value['values'] == {'left_distance': 0.42, 'right_distance': None, 'rear_distance': .775}
    assert value['sequence'] == 37
    assert decode_status(payload[:-1]) is None
    assert decode_status(struct.pack('>HHHBB', 0, 1, 2, 0xff, 1)) is None
    assert decode_status(struct.pack('>HHHBB', 9999, 1, 2, 1, 1))['values']['left_distance'] is None


def test_diag_mapping_and_classic_can_flags():
    diag = decode_diag(bytes([0x0e, 0, 0, 12, 0x71, 0, 0, 44]))
    assert diag['presence_mask'] == 14
    assert diag['init_status'] == [0, 12, 0]
    assert diag['fail_stage'] == [0, 0x71, 0]
    assert diag['seq'] == 44
    p = struct.pack('=IB3x8s', CAN_ID_TOF_STATUS, 8, bytes(8))
    assert decode_can_frame(p)[0] == CAN_ID_TOF_STATUS
    assert decode_can_frame(struct.pack('=IB3x8s', CAN_ID_TOF_STATUS | 0x80000000, 8, bytes(8))) is None
    assert decode_can_frame(struct.pack('=IB3x8s', CAN_ID_TOF_STATUS, 4, bytes(8))) is None
    assert decode_can_frame(struct.pack('=IB3x8s', 0x200, 8, bytes(8))) is None


def test_fresh_invalid_and_stale_samples_never_fabricate_data():
    clock = [100.]
    receiver = CanTofObserver(time_source=lambda: clock[0])
    assert receiver.snapshot()['status_count'] == 0
    receiver.process(CAN_ID_TOF_STATUS, struct.pack('>HHHBB', 420, 1200, 1000, 7, 3))
    snap = receiver.snapshot()
    assert snap['values']['left_distance']['valid']
    assert snap['values']['left_distance']['value'] == .42
    receiver.process(CAN_ID_TOF_STATUS, struct.pack('>HHHBB', 420, 1200, 1000, 4, 4))
    assert receiver.snapshot()['values']['left_distance']['value'] is None
    assert receiver.snapshot()['values']['rear_distance']['value'] == 1.
    clock[0] = 103.
    assert receiver.snapshot()['values']['rear_distance']['stale']
    assert receiver.snapshot()['values']['rear_distance']['value'] is None


def test_adapter_keeps_all_original_can_motor_methods():
    assert CanChassis._v102_tof_enabled
    class FakeSocket:
        def __init__(self): self.sent = []
        def bind(self, address): self.bound = address
        def send(self, frame): self.sent.append(frame); return len(frame)
    fake = FakeSocket()
    chassis = CanChassis('robot_01', socket_factory=lambda *_: fake, ping=False)
    assert not hasattr(chassis, '_v102_tof_observer')
    assert chassis.telemetry()['source'] == 'hardware'
    assert chassis.telemetry()['left_distance'] is None
    chassis.send_stop()
    assert len(fake.sent) >= 2


def test_compatibility_hook_only_wraps_constructor_and_telemetry():
    class Original:
        can_available = True
        def __init__(self, *args, **kwargs):
            self.can_interface = 'can0'
        def telemetry(self):
            return {'source': 'hardware', 'left_distance': None}
        def send_pwm(self, a):
            return ('original_motor', a)
    enable_tof_observer(Original)
    enable_tof_observer(Original)  # idempotent
    test = Original(socket_factory=MagicMock())
    assert test.send_pwm(7) == ('original_motor', 7)
    assert 'tof_can_rx' not in test.telemetry()
    observer = CanTofObserver()
    test._v102_tof_observer = observer
    observer.process(CAN_ID_TOF_DIAG, bytes([0x02,0,0,8,0x71,0,0,1]))
    observer.process(CAN_ID_TOF_STATUS, struct.pack('>HHHBB', 430, 510, 490, 7, 2))
    data = test.telemetry()
    assert data['left_distance'] == .43
    assert data['tof_can_rx'] == 1
    assert data['tof_can_diag']['init_status'] == [0,8,0]
    assert data['sensor_frame']['values']['left_distance']['valid']
