import asyncio
import math
from contextlib import suppress
from datetime import datetime, timezone
from typing import Any

from .base import Chassis, Emitter
from .program_runtime import display_text, ensure_boolean, ensure_number, evaluate, repeat_count
from .program_runtime import loop_limit
from .udp_transport import UdpTransport


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class VirtualChassis(Chassis):
    def __init__(self, robot_id: str) -> None:
        self.robot_id = robot_id
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.wz = 0.0
        self.speed = 0.3
        self.program_state = "stopped"
        self.current_block_id: str | None = None
        self.run_id: str | None = None
        self.joints = [90.0, 90.0, 90.0]
        self._task: asyncio.Task | None = None
        self.variables: dict[str, Any] = {}
        self.udp = UdpTransport()
        self.leds: dict[int, float] = {1: 0.0, 2: 0.0, 3: 0.0}
        self.led_breathe_periods: dict[int, float] = {}

    async def start_program(self, program: dict[str, Any], run_id: str | None, emit: Emitter) -> None:
        if self._task is not None and not self._task.done():
            await emit("error", {"robot_id": self.robot_id, "run_id": run_id, "code": "robot_busy", "message": "robot is running"})
            return
        self.run_id = run_id
        self.program_state = "running"
        self.current_block_id = program.get("start_block_id")
        self.variables.clear()
        await emit("program_started", {"robot_id": self.robot_id, "run_id": run_id, "current_block_id": self.current_block_id})
        self._task = asyncio.create_task(self._run(program["program"], emit), name=f"virtual-chassis-{self.robot_id}")

    async def stop(self, run_id: str | None, emit: Emitter | None = None, reason: str = "user") -> None:
        running = self._task is not None and not self._task.done()
        if running:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        self._zero()
        self.program_state = "stopped"
        self.current_block_id = None
        if emit is not None:
            await emit("program_stopped", {"robot_id": self.robot_id, "run_id": run_id or self.run_id, "reason": reason, "current_block_id": None})

    def telemetry(self) -> dict[str, Any]:
        return {
            "source": "simulation", "chassis_mode": "virtual",
            "robot_id": self.robot_id,
            "run_id": self.run_id,
            "timestamp": now(),
            "x": round(self.x, 4),
            "y": round(self.y, 4),
            "yaw": round(self.yaw, 2),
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
            "trail": [{"x": round(self.x, 4), "y": round(self.y, 4)}],
            "obstacles": [],
            "joints": self.joints.copy(),
            "avoidance": False,
        }

    async def _run(self, program: list[dict[str, Any]], emit: Emitter) -> None:
        try:
            async with asyncio.timeout(120):
                await self._execute(program, emit)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._zero()
            self.program_state = "stopped"
            await emit("error", {"robot_id": self.robot_id, "run_id": self.run_id, "message": str(exc), "current_block_id": self.current_block_id})
        else:
            self._zero()
            self.program_state = "stopped"
            await emit("program_finished", {"robot_id": self.robot_id, "run_id": self.run_id, "current_block_id": self.current_block_id})
            self.current_block_id = None

    async def _execute(self, program: list[dict[str, Any]], emit: Emitter, depth: int = 0) -> None:
        if depth > 20:
            raise RuntimeError("program nesting is too deep")
        for command in program:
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
                led = int(command["led"])
                self.led_breathe_periods.pop(led, None)
                self.leds[led] = float(command["brightness"])
            elif op == "led_breathe":
                led = int(command["led"])
                self.led_breathe_periods[led] = float(command["period_s"])
            elif op == "led_breathe_stop":
                self.led_breathe_periods.pop(int(command["led"]), None)
            elif op == "udp_send":
                value = evaluate(command["message"], self.variables, self.telemetry())
                text = display_text(value)
                await self.udp.send(command["target_ip"], int(command["port"]), text)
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
                self._zero()
                try:
                    text, source_ip, source_port = await self.udp.receive(
                        command["source_ip"],
                        int(command["port"]),
                        float(command["timeout_s"]),
                    )
                    self.variables[command["variable"]] = text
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
                    self.variables[command["variable"]] = ""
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
                self.speed = command["value"]
            elif op == "move":
                await self._move({"forward": 0, "backward": 180, "left": 90, "right": -90}[command["direction"]], command["distance_m"])
            elif op == "rotate":
                await self._rotate(command["angle_deg"])
            elif op == "goto":
                await self._goto(command["x"], command["y"])
            elif op == "wait":
                await asyncio.sleep(command["seconds"])
            elif op == "stop":
                self._zero()
            elif op == "servo":
                self.joints[command["joint"] - 1] = command["angle_deg"]
            elif op == "servo_reset":
                self.joints = [90.0, 90.0, 90.0]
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
        angle = math.radians(self.yaw + relative_angle)
        await self._goto(self.x + math.cos(angle) * distance, self.y + math.sin(angle) * distance)

    async def _goto(self, x: float, y: float) -> None:
        while True:
            distance = math.hypot(x - self.x, y - self.y)
            if distance <= 0.005:
                self._zero()
                return
            step = min(self.speed * 0.1, distance)
            angle = math.atan2(y - self.y, x - self.x)
            self.vx = math.cos(angle) * self.speed
            self.vy = math.sin(angle) * self.speed
            self.x += math.cos(angle) * step
            self.y += math.sin(angle) * step
            await asyncio.sleep(0.1)

    async def _rotate(self, angle: float) -> None:
        sign = 1 if angle >= 0 else -1
        speed = max(1.0, 90.0 * self.speed)
        remaining = abs(angle)
        self.wz = sign * speed
        while remaining > 0.1:
            step = min(speed * 0.1, remaining)
            self.yaw = (self.yaw + sign * step + 180) % 360 - 180
            remaining -= step
            await asyncio.sleep(0.1)
        self.wz = 0.0

    def _zero(self) -> None:
        self.vx = 0.0
        self.vy = 0.0
        self.wz = 0.0
