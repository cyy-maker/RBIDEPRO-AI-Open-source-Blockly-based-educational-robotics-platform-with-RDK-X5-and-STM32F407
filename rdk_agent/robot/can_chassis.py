import asyncio
from contextlib import suppress
from datetime import datetime, timezone
import math
import socket
import struct
import time
from typing import Any, Callable

from .base import Chassis, Emitter
from .program_runtime import display_text, ensure_boolean, ensure_number, evaluate, repeat_count
from .led_controller import LedController
from .udp_transport import UdpTransport
from .sensors import SensorRegistry
from .program_runtime import loop_limit


CAN_ID_PING = 0x100
CAN_ID_PING_REPLY = 0x101
CAN_ID_PWM = 0x200
CAN_ID_STOP = 0x202
PING_RETRIES = 5
PING_RETRY_DELAY_SECONDS = 0.4

_CAN_FRAME_FORMAT = "=IB3x8s"
_CAN_FRAME_SIZE = struct.calcsize(_CAN_FRAME_FORMAT)


class CanChassisError(RuntimeError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clamp(value: float, minimum: float, maximum: float) -> float:
    return min(max(value, minimum), maximum)


def normalize_angle(angle: float) -> float:
    return (angle + 180.0) % 360.0 - 180.0


# 经典 CAN 数据区最多 8 字节；格式必须与 Linux SocketCAN 结构一致。
# Classic CAN carries at most eight data bytes; match the Linux SocketCAN frame layout.
def pack_can_frame(can_id: int, data: bytes) -> bytes:
    if len(data) > 8:
        raise ValueError("classic CAN payload cannot exceed 8 bytes")
    return struct.pack(_CAN_FRAME_FORMAT, can_id, len(data), data.ljust(8, b"\x00"))


# 按 DLC 提取实际有效载荷，避免把填充字节当成协议数据。
# Use DLC to recover the actual payload, not its padded bytes.
def unpack_can_frame(frame: bytes) -> tuple[int, bytes]:
    can_id, dlc, data = struct.unpack(_CAN_FRAME_FORMAT, frame[:_CAN_FRAME_SIZE])
    return can_id & 0x1FFFFFFF, data[:dlc]


class CanChassis(Chassis):
    def __init__(
        self,
        robot_id: str,
        can_interface: str = "can0",
        max_pwm: float = 0.20,
        control_period: float = 0.10,
        linear_speed_mps: float = 0.15,
        lateral_speed_mps: float = 0.04,
        angular_speed_dps: float = 60.0,
        socket_factory: Callable[..., Any] | None = None,
        ping: bool = True,
    ) -> None:
        self.robot_id = robot_id
        self.can_interface = can_interface or "can0"
        self.max_pwm = clamp(max_pwm, 0.0, 1.0)
        self.control_period = max(0.02, control_period)
        self.linear_speed_mps = max(0.001, linear_speed_mps)
        self.lateral_speed_mps = max(0.001, lateral_speed_mps)
        self.angular_speed_dps = max(0.001, angular_speed_dps)

        self.estimated_x = 0.0
        self.estimated_y = 0.0
        self.estimated_heading = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.wz = 0.0
        self.speed = 0.3
        self.program_state = "stopped"
        self.current_block_id: str | None = None
        self.run_id: str | None = None
        self.joints = [90.0, 90.0, 90.0]
        self._task: asyncio.Task | None = None
        self._socket: Any | None = None
        self.can_available = False
        self.variables: dict[str, Any] = {}
        self.leds = LedController()
        self.udp = UdpTransport()
        self.sensors = SensorRegistry()
        self._steps = 0

        self._open_can(socket_factory, ping)

    async def start_program(self, program: dict[str, Any], run_id: str | None, emit: Emitter) -> None:
        # RBIDE_LED_ONLY_SAFE_OPS_V5: no motion may execute without CAN.
        safe_ops = {"led_set", "led_breathe", "led_breathe_stop", "wait", "print",
                    "screen_write", "screen_clear", "set_variable", "change_variable", "stop"}
        # RBIDEPRO_UDP_ONLY_WHEN_CAN_DISCONNECTED_V1
        safe_ops.update({"udp_send", "udp_receive"})
        ops = program.get("program")
        led_only = (isinstance(ops, list) and len(ops) > 0
                    and all(isinstance(cmd, dict) and cmd.get("op") in safe_ops for cmd in ops)
                    and any(cmd.get("op") in {"led_set", "led_breathe", "led_breathe_stop", "udp_send", "udp_receive"} for cmd in ops))
        if not self.can_available and not led_only:
            await self._stop_outputs(force=True)
            await emit(
                "error",
                {
                    "robot_id": self.robot_id,
                    "run_id": run_id,
                    "code": "can_unavailable",
                    "message": "CAN chassis unavailable",
                    "current_block_id": None,
                },
            )
            return
        if self._task is not None and not self._task.done():
            await emit("error", {"robot_id": self.robot_id, "run_id": run_id, "code": "robot_busy", "message": "robot is running"})
            return
        self.run_id = run_id
        self.program_state = "running"
        self.current_block_id = program.get("start_block_id")
        self.variables.clear()
        await emit("program_started", {"robot_id": self.robot_id, "run_id": run_id, "current_block_id": self.current_block_id})
        self._task = asyncio.create_task(self._run(program["program"], emit), name=f"can-chassis-{self.robot_id}")

    async def stop(self, run_id: str | None, emit: Emitter | None = None, reason: str = "user") -> None:
        running = self._task is not None and not self._task.done()
        if running:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        await self._stop_outputs(force=True)
        await self._stop_leds(release=reason in {"disconnect", "shutdown"})
        self.program_state = "stopped"
        self.current_block_id = None
        if emit is not None:
            await emit("program_stopped", {"robot_id": self.robot_id, "run_id": run_id or self.run_id, "reason": reason, "current_block_id": None})

    def telemetry(self) -> dict[str, Any]:
        frame = self.sensors.sample()
        return {
            "robot_id": self.robot_id,
            "run_id": self.run_id,
            "timestamp": now(),
            "x": round(self.estimated_x, 4),
            "y": round(self.estimated_y, 4),
            "yaw": round(self.estimated_heading, 2),
            "vx": round(self.vx, 4),
            "vy": round(self.vy, 4),
            "wz": round(self.wz, 2),
            "front_distance": None,
            "left_distance": None,
            "right_distance": None,
            "rear_distance": None,
            "left_force": 0.0,
            "right_force": 0.0,
            "rear_force": 0.0,
            "battery": None,
            "program_state": self.program_state,
            "current_block_id": self.current_block_id,
            "target": None,
            "path": [],
            "trail": [{"x": round(self.estimated_x, 4), "y": round(self.estimated_y, 4)}],
            "obstacles": [],
            "joints": self.joints.copy(),
            "avoidance": False,
            "chassis_mode": "can",
            "source": "hardware",
            "sensor_frame": frame,
            **{name: sample["value"] for name, sample in frame["values"].items()},
            "pose_source": "command_estimate",
        }

    def send_pwm(self, m1: float, m2: float, m3: float, m4: float) -> None:
        values = [self._pwm_to_int(value) for value in (m1, m2, m3, m4)]
        payload = struct.pack(">hhhh", *values)
        self._send_frame(CAN_ID_PWM, payload)

    def send_stop(self) -> None:
        self._send_frame(CAN_ID_STOP, b"", force=True)
        self._send_frame(CAN_ID_PWM, b"\x00" * 8, force=True)

    def _open_can(self, socket_factory: Callable[..., Any] | None, ping: bool) -> None:
        try:
            af_can = getattr(socket, "AF_CAN", None)
            sock_raw = getattr(socket, "SOCK_RAW", None)
            can_raw = getattr(socket, "CAN_RAW", None)
            if socket_factory is None:
                if af_can is None or sock_raw is None or can_raw is None:
                    print("[CanChassis] CAN chassis unavailable: SocketCAN is not supported")
                    return
                raw_socket = socket.socket(af_can, sock_raw, can_raw)
            else:
                raw_socket = socket_factory(af_can or 0, sock_raw or 0, can_raw or 0)
            raw_socket.bind((self.can_interface,))
            self._socket = raw_socket
            print(f"[CanChassis] opened {self.can_interface}")
            if ping and not self._ping_with_retries():
                self._stop_outputs_sync(force=True)
                print("[CanChassis] CAN chassis unavailable: ping failed")
                return
            self.can_available = True
        except OSError as exc:
            print(f"[CanChassis] CAN chassis unavailable: {exc}")

    def _ping_with_retries(self) -> bool:
        for attempt in range(1, PING_RETRIES + 1):
            if self._ping():
                return True
            if attempt < PING_RETRIES:
                print(f"[CanChassis] ping failed, retry {attempt}/{PING_RETRIES}")
                time.sleep(PING_RETRY_DELAY_SECONDS)
        return False

    def _ping(self) -> bool:
        if self._socket is None:
            return False
        old_timeout = self._get_timeout()
        self._set_timeout(0.2)
        try:
            self._send_frame(CAN_ID_PING, b"\xA5\x01", force=True)
            deadline = time.monotonic() + 0.2
            while time.monotonic() < deadline:
                try:
                    frame = self._socket.recv(_CAN_FRAME_SIZE)
                except (TimeoutError, socket.timeout, OSError):
                    return False
                if len(frame) < _CAN_FRAME_SIZE:
                    continue
                can_id, data = unpack_can_frame(frame)
                if can_id == CAN_ID_PING_REPLY and data == b"\x5A\x01\x00\x01":
                    return True
            return False
        finally:
            self._set_timeout(old_timeout)

    async def _run(self, program: list[dict[str, Any]], emit: Emitter) -> None:
        self._steps = 0
        try:
            async with asyncio.timeout(120):
                await self._execute(program, emit)
        except asyncio.CancelledError:
            await self._stop_outputs(force=True)
            await self._stop_leds(release=False)
            self.program_state = "stopped"
            raise
        except Exception as exc:
            await self._stop_outputs(force=True)
            await self._stop_leds(release=False)
            self.program_state = "stopped"
            if isinstance(exc, CanChassisError):
                self.can_available = False
            await emit("error", {"robot_id": self.robot_id, "run_id": self.run_id, "message": str(exc), "current_block_id": self.current_block_id})
        else:
            await self._stop_outputs()
            self.program_state = "stopped"
            await emit("program_finished", {"robot_id": self.robot_id, "run_id": self.run_id, "current_block_id": self.current_block_id})
            self.current_block_id = None

    async def _execute(self, program: list[dict[str, Any]], emit: Emitter, depth: int = 0) -> None:
        if depth > 20:
            raise RuntimeError("program nesting is too deep")
        for command in program:
            self._steps += 1
            if self._steps > 10_000:
                raise RuntimeError("program exceeded 10000 steps")
            await asyncio.sleep(0)
            self.current_block_id = command["block_id"]
            op = command["op"]
            if op == "set_variable":
                self.variables[command["name"]] = evaluate(command["value"], self.variables, self.telemetry())
            elif op == "change_variable":
                name = command["name"]
                if name not in self.variables:
                    raise ValueError(f"variable {name} is not set")
                self.variables[name] = ensure_number(self.variables[name], self.current_block_id) + ensure_number(evaluate(command["delta"], self.variables, self.telemetry()), command["delta"]["block_id"])
            elif op == "print":
                value = evaluate(command["value"], self.variables, self.telemetry())
                await emit("program_output", {"robot_id": self.robot_id, "run_id": self.run_id, "block_id": self.current_block_id, "text": display_text(value), "value": value})
            elif op == "screen_write":
                value = evaluate(command["value"], self.variables, self.telemetry())
                await emit("screen_output", {"robot_id": self.robot_id, "run_id": self.run_id, "block_id": self.current_block_id, "text": display_text(value), "value": value})
            elif op == "screen_clear":
                await emit("screen_clear", {"robot_id": self.robot_id, "run_id": self.run_id, "block_id": self.current_block_id})
            elif op == "led_set":
                await self.leds.set_brightness(int(command["led"]), float(command["brightness"]))
            elif op == "led_breathe":
                await self.leds.breathe(int(command["led"]), float(command["period_s"]))
            elif op == "led_breathe_stop":
                await self.leds.stop_breathe(int(command["led"]))
            elif op == "udp_send":
                value = evaluate(
                    command["message"],
                    self.variables,
                    self.telemetry(),
                )

                text = display_text(value)

                await self.udp.send(
                    command["target_ip"],
                    int(command["port"]),
                    text,
                )

                await emit(
                    "udp_sent",
                    {
                        "robot_id": self.robot_id,
                        "run_id": self.run_id,
                        "block_id": self.current_block_id,
                        "target_ip": command["target_ip"],
                        "port": int(command["port"]),
                        "text": text,
                    },
                )

            elif op == "udp_receive":
                # 接收网络数据之前先明确停止底盘输出。
                await self._stop_outputs(force=True)

                try:
                    text, source_ip, source_port = (
                        await self.udp.receive(
                            command["source_ip"],
                            int(command["port"]),
                            float(command["timeout_s"]),
                        )
                    )

                    self.variables[
                        command["variable"]
                    ] = text

                    await emit(
                        "udp_received",
                        {
                            "robot_id": self.robot_id,
                            "run_id": self.run_id,
                            "block_id": self.current_block_id,
                            "source_ip": source_ip,
                            "source_port": source_port,
                            "port": int(command["port"]),
                            "text": text,
                            "variable": command["variable"],
                        },
                    )

                except TimeoutError:
                    self.variables[
                        command["variable"]
                    ] = ""

                    await emit(
                        "udp_timeout",
                        {
                            "robot_id": self.robot_id,
                            "run_id": self.run_id,
                            "block_id": self.current_block_id,
                            "source_ip": command["source_ip"],
                            "port": int(command["port"]),
                        },
                    )

            elif op == "set_speed":
                self.speed = clamp(command["value"], 0.0, 1.0)
            elif op == "move":
                print(f"[CanChassis] run move {command['direction']} {command['distance_m']}")
                await self._move({"forward": 0, "backward": 180, "left": 90, "right": -90}[command["direction"]], command["distance_m"])
            elif op == "rotate":
                print(f"[CanChassis] run rotate {command['angle_deg']}")
                await self._rotate(command["angle_deg"])
            elif op == "goto":
                print(f"[CanChassis] run goto {command['x']} {command['y']}")
                await self._goto(command["x"], command["y"])
            elif op == "wait":
                await self._stop_outputs()
                await asyncio.sleep(command["seconds"])
            elif op == "stop":
                await self._stop_outputs(force=True)
            elif op in {"servo", "servo_reset"}:
                print(f"[CanChassis] {op} not supported")
            elif op == "repeat":
                for _ in range(repeat_count(command["count"], self.variables, self.telemetry())):
                    await self._execute(command["body"], emit, depth + 1)
            elif op == "until":
                iterations = 0
                while not ensure_boolean(evaluate(command["condition"], self.variables, self.telemetry()), command["condition"]["block_id"]):
                    iterations += 1
                    if iterations > loop_limit():
                        raise RuntimeError("until loop exceeded configured iteration limit")
                    await asyncio.sleep(0)
                    await self._execute(command["body"], emit, depth + 1)
            elif op == "if":
                branch = "then_body" if ensure_boolean(evaluate(command["condition"], self.variables, self.telemetry()), command["condition"]["block_id"]) else "else_body"
                await self._execute(command[branch], emit, depth + 1)
            await asyncio.sleep(0)

    async def _move(self, relative_angle: float, distance: float) -> None:
        if distance <= 0:
            await self._stop_outputs()
            return
        angle = math.radians(self.estimated_heading + relative_angle)
        target_x = self.estimated_x + math.cos(angle) * distance
        target_y = self.estimated_y + math.sin(angle) * distance
        local_angle = math.radians(relative_angle)
        await self._drive_translation(math.cos(local_angle), math.sin(local_angle), distance, target_x, target_y)

    async def _goto(self, x: float, y: float) -> None:
        dx = x - self.estimated_x
        dy = y - self.estimated_y
        distance = math.hypot(dx, dy)
        if distance <= 0.005:
            await self._stop_outputs()
            self.estimated_x = x
            self.estimated_y = y
            return
        local_dx, local_dy = self._world_delta_to_local(dx, dy)
        await self._drive_goto(local_dx, local_dy, x, y)

    async def _rotate(self, angle: float) -> None:
        if abs(angle) <= 0.1:
            await self._stop_outputs()
            return
        sign = 1.0 if angle >= 0 else -1.0
        angular_speed = self._current_angular_speed()
        duration = abs(angle) / angular_speed
        target_heading = normalize_angle(self.estimated_heading + angle)
        await self._drive_motion(duration, 0.0, 0.0, sign, 0.0, angular_speed, None, target_heading)

    async def _drive_translation(self, local_x: float, local_y: float, distance: float, target_x: float, target_y: float) -> None:
        linear_speed = self._current_linear_speed()
        duration = distance / linear_speed
        await self._drive_motion(duration, local_x, local_y, 0.0, linear_speed, 0.0, (target_x, target_y), None)

    async def _drive_goto(self, local_dx: float, local_dy: float, target_x: float, target_y: float) -> None:
        linear_speed = self._current_linear_speed()
        lateral_speed = self._current_lateral_speed()
        tx = abs(local_dx) / linear_speed if abs(local_dx) > 0 else 0.0
        ty = abs(local_dy) / lateral_speed if abs(local_dy) > 0 else 0.0
        duration = max(tx, ty)
        distance = math.hypot(local_dx, local_dy)
        if duration <= 0 or distance <= 0:
            await self._stop_outputs()
            return
        local_x_unit = local_dx / distance
        local_y_unit = local_dy / distance
        await self._drive_motion(
            duration,
            local_x_unit,
            local_y_unit,
            0.0,
            linear_speed,
            0.0,
            (target_x, target_y),
            None,
            velocity_local_x=local_dx / duration,
            velocity_local_y=-local_dy / duration,
        )

    async def _drive_motion(
        self,
        duration: float,
        local_x_unit: float,
        local_y_unit: float,
        wz_unit: float,
        linear_speed: float,
        angular_speed: float,
        target_xy: tuple[float, float] | None,
        target_heading: float | None,
        velocity_local_x: float | None = None,
        velocity_local_y: float | None = None,
    ) -> None:
        if duration <= 0:
            await self._stop_outputs()
            return
        loop = asyncio.get_running_loop()
        end_time = loop.time() + duration
        pwm_scale = self._current_pwm()
        wheels = self._mix_wheels(local_x_unit, local_y_unit, wz_unit)
        motion_local_x = local_x_unit * linear_speed if velocity_local_x is None else velocity_local_x
        motion_local_y = local_y_unit * linear_speed if velocity_local_y is None else velocity_local_y
        motion_wz = wz_unit * angular_speed
        try:
            while True:
                remaining = end_time - loop.time()
                if remaining <= 0:
                    break
                self._apply_velocity(motion_local_x, motion_local_y, motion_wz)
                self.send_pwm(*(wheel * pwm_scale for wheel in wheels))
                step = min(self.control_period, remaining)
                await asyncio.sleep(step)
                self._integrate(motion_local_x, motion_local_y, motion_wz, step)
            if target_xy is not None:
                self.estimated_x, self.estimated_y = target_xy
            if target_heading is not None:
                self.estimated_heading = target_heading
        finally:
            await self._stop_outputs()

    def _mix_wheels(self, vx: float, vy: float, wz: float) -> list[float]:
        rotation = -wz
        wheels = [
            vx + vy + rotation,
            vx - vy - rotation,
            vx - vy + rotation,
            vx + vy - rotation,
        ]
        max_abs = max(1.0, *(abs(value) for value in wheels))
        return [value / max_abs for value in wheels]

    def _world_delta_to_local(self, dx: float, dy: float) -> tuple[float, float]:
        heading = math.radians(self.estimated_heading)
        local_x = math.cos(heading) * dx + math.sin(heading) * dy
        local_y = math.sin(heading) * dx - math.cos(heading) * dy
        return local_x, local_y

    def _current_pwm(self) -> float:
        return self.max_pwm * clamp(self.speed, 0.0, 1.0)

    def _current_linear_speed(self) -> float:
        return max(0.001, self.linear_speed_mps * clamp(self.speed, 0.0, 1.0))

    def _current_lateral_speed(self) -> float:
        return max(0.001, self.lateral_speed_mps * clamp(self.speed, 0.0, 1.0))

    def _current_angular_speed(self) -> float:
        return max(0.001, self.angular_speed_dps * clamp(self.speed, 0.0, 1.0))

    def _pwm_to_int(self, value: float) -> int:
        limited = clamp(value, -self.max_pwm, self.max_pwm)
        return int(round(limited * 1000.0))

    def _apply_velocity(self, local_vx: float, local_vy: float, wz: float) -> None:
        heading = math.radians(self.estimated_heading)
        self.vx = math.cos(heading) * local_vx - math.sin(heading) * local_vy
        self.vy = math.sin(heading) * local_vx + math.cos(heading) * local_vy
        self.wz = wz

    def _integrate(self, local_vx: float, local_vy: float, wz: float, dt: float) -> None:
        self._apply_velocity(local_vx, local_vy, wz)
        self.estimated_x += self.vx * dt
        self.estimated_y += self.vy * dt
        self.estimated_heading = normalize_angle(self.estimated_heading + wz * dt)

    def _zero(self) -> None:
        self.vx = 0.0
        self.vy = 0.0
        self.wz = 0.0

    async def _stop_leds(self, release: bool = False) -> None:
        try:
            if release:
                await self.leds.cleanup()
            else:
                await self.leds.all_off()
        except Exception as exc:
            print(f"[CanChassis] LED cleanup error: {exc}")

    async def _stop_outputs(self, force: bool = False) -> None:
        self._zero()
        try:
            self.send_stop() if not force else self._send_stop_force()
            print("[CanChassis] STOP")
        except CanChassisError as exc:
            self.can_available = False
            print(f"[CanChassis] CAN error {exc}")

    def _stop_outputs_sync(self, force: bool = False) -> None:
        self._zero()
        try:
            self.send_stop() if not force else self._send_stop_force()
            print("[CanChassis] STOP")
        except CanChassisError as exc:
            print(f"[CanChassis] CAN error {exc}")

    def _send_stop_force(self) -> None:
        self._send_frame(CAN_ID_STOP, b"", force=True)
        self._send_frame(CAN_ID_PWM, b"\x00" * 8, force=True)

    def _send_frame(self, can_id: int, data: bytes, force: bool = False) -> None:
        if self._socket is None or (not self.can_available and not force):
            raise CanChassisError("CAN chassis unavailable")
        frame = pack_can_frame(can_id, data)
        try:
            sent = self._socket.send(frame)
        except OSError as exc:
            raise CanChassisError(str(exc)) from exc
        if sent != len(frame):
            raise CanChassisError("short CAN frame write")

    def _get_timeout(self) -> float | None:
        if self._socket is not None and hasattr(self._socket, "gettimeout"):
            return self._socket.gettimeout()
        return None

    def _set_timeout(self, timeout: float | None) -> None:
        if self._socket is not None and hasattr(self._socket, "settimeout"):
            self._socket.settimeout(timeout)
