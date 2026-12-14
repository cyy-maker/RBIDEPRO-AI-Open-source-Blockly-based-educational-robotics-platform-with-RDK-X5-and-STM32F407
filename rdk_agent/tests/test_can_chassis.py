import asyncio
import os
import struct
import unittest
from unittest.mock import patch

from config import load_config
from robot import VirtualChassis
from robot.can_chassis import CAN_ID_PWM, CAN_ID_STOP, CanChassis, pack_can_frame, unpack_can_frame


class FakeCanSocket:
    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.recv_frames: list[bytes] = []
        self.timeout = None
        self.bound = None

    def bind(self, address) -> None:
        self.bound = address

    def send(self, frame: bytes) -> int:
        self.sent.append(frame)
        return len(frame)

    def recv(self, size: int) -> bytes:
        if not self.recv_frames:
            raise TimeoutError()
        return self.recv_frames.pop(0)

    def settimeout(self, timeout) -> None:
        self.timeout = timeout

    def gettimeout(self):
        return self.timeout


def make_chassis(fake: FakeCanSocket | None = None) -> CanChassis:
    fake = fake or FakeCanSocket()
    return CanChassis("robot_01", max_pwm=0.20, socket_factory=lambda *_: fake, ping=False)


def frame_parts(frame: bytes) -> tuple[int, bytes]:
    return unpack_can_frame(frame)


def number(value, block_id="number"):
    return {"kind": "number", "value": float(value), "block_id": block_id}


def text(value, block_id="text"):
    return {"kind": "text", "value": value, "block_id": block_id}


def variable(name, block_id="variable"):
    return {"kind": "variable", "name": name, "block_id": block_id}


def add(left, right, block_id="add"):
    return {"kind": "arithmetic", "operator": "ADD", "left": left, "right": right, "block_id": block_id}


class CanChassisTests(unittest.TestCase):
    def test_forward_wheel_mixing(self) -> None:
        self.assertEqual(make_chassis()._mix_wheels(1, 0, 0), [1, 1, 1, 1])

    def test_backward_wheel_mixing(self) -> None:
        self.assertEqual(make_chassis()._mix_wheels(-1, 0, 0), [-1, -1, -1, -1])

    def test_right_strafe_wheel_mixing(self) -> None:
        self.assertEqual(make_chassis()._mix_wheels(0, -1, 0), [-1, 1, 1, -1])

    def test_left_strafe_wheel_mixing(self) -> None:
        self.assertEqual(make_chassis()._mix_wheels(0, 1, 0), [1, -1, -1, 1])

    def test_rotate_sign_matches_virtual_ccw_positive(self) -> None:
        chassis = make_chassis()
        self.assertEqual(chassis._mix_wheels(0, 0, 1), [-1, 1, -1, 1])
        self.assertEqual(chassis._mix_wheels(0, 0, -1), [1, -1, 1, -1])

    def test_goto_heading_zero_positive_x_commands_forward(self) -> None:
        chassis = make_chassis()
        local_x, local_y = chassis._world_delta_to_local(1.0, 0.0)
        self.assertEqual(chassis._mix_wheels(local_x, local_y, 0), [1, 1, 1, 1])

    def test_goto_heading_zero_negative_x_commands_backward(self) -> None:
        chassis = make_chassis()
        local_x, local_y = chassis._world_delta_to_local(-1.0, 0.0)
        self.assertEqual(chassis._mix_wheels(local_x, local_y, 0), [-1, -1, -1, -1])

    def test_goto_heading_zero_positive_y_commands_left(self) -> None:
        chassis = make_chassis()
        local_x, local_y = chassis._world_delta_to_local(0.0, 1.0)
        self.assertEqual(chassis._mix_wheels(local_x, local_y, 0), [-1, 1, 1, -1])

    def test_goto_heading_zero_negative_y_commands_right(self) -> None:
        chassis = make_chassis()
        local_x, local_y = chassis._world_delta_to_local(0.0, -1.0)
        self.assertEqual(chassis._mix_wheels(local_x, local_y, 0), [1, -1, -1, 1])

    def test_pwm_clamp_uses_real_max_pwm(self) -> None:
        fake = FakeCanSocket()
        chassis = make_chassis(fake)
        chassis.send_pwm(1.0, -1.0, 0.5, -0.5)
        can_id, payload = frame_parts(fake.sent[-1])
        self.assertEqual(can_id, CAN_ID_PWM)
        self.assertEqual(struct.unpack(">hhhh", payload), (200, -200, 200, -200))

    def test_pwm_payload_is_big_endian_int16(self) -> None:
        fake = FakeCanSocket()
        chassis = make_chassis(fake)
        chassis.send_pwm(0.2, -0.2, 0.0, 0.001)
        _, payload = frame_parts(fake.sent[-1])
        self.assertEqual(payload, b"\x00\xC8\xFF\x38\x00\x00\x00\x01")

    def test_stop_sends_stop_and_zero_pwm(self) -> None:
        fake = FakeCanSocket()
        chassis = make_chassis(fake)
        chassis.send_stop()
        stop_id, stop_payload = frame_parts(fake.sent[-2])
        pwm_id, pwm_payload = frame_parts(fake.sent[-1])
        self.assertEqual((stop_id, stop_payload), (CAN_ID_STOP, b""))
        self.assertEqual((pwm_id, pwm_payload), (CAN_ID_PWM, b"\x00" * 8))

    def test_default_chassis_mode_loads_virtual(self) -> None:
        with patch("config._load_env_file", lambda _: None), patch.dict(os.environ, {}, clear=True):
            config = load_config()
        self.assertEqual(config.chassis_mode, "virtual")
        self.assertEqual(config.real_lateral_speed_mps, 0.04)
        self.assertIsInstance(VirtualChassis(config.robot_id), VirtualChassis)

    def test_pack_can_frame_uses_classic_can_dlc(self) -> None:
        can_id, dlc, data = struct.unpack("=IB3x8s", pack_can_frame(0x200, b"\x01\x02"))
        self.assertEqual(can_id, 0x200)
        self.assertEqual(dlc, 2)
        self.assertEqual(data[:2], b"\x01\x02")

    def test_virtual_chassis_runs_v07_print_without_hardware(self) -> None:
        async def scenario() -> None:
            chassis = VirtualChassis("robot_01")
            events: list[tuple[str, dict]] = []

            async def emit(event_type: str, data: dict) -> None:
                events.append((event_type, data))

            await chassis.start_program({
                "version": 1,
                "robot_id": "robot_01",
                "start_block_id": "start",
                "program": [
                    {"op": "set_variable", "name": "x", "value": number(10, "x-value"), "block_id": "set-x"},
                    {"op": "set_variable", "name": "x", "value": add(variable("x", "x-ref"), number(5, "five"), "plus"), "block_id": "set-x-plus"},
                    {"op": "print", "value": variable("x", "x-print"), "block_id": "print-x"},
                    {"op": "repeat", "count": 2, "body": [
                        {"op": "print", "value": text("A", "a-text"), "block_id": "print-a"},
                    ], "block_id": "repeat"},
                ],
            }, "run-1", emit)
            await asyncio.wait_for(chassis._task, timeout=1)
            self.assertEqual([data["text"] for event, data in events if event == "program_output"], ["15", "A", "A"])
            self.assertEqual(chassis.program_state, "stopped")

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
