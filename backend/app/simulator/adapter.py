import asyncio
from collections import deque
from contextlib import suppress
from datetime import datetime, timezone
import heapq
import math
import time
import os
import uuid
from typing import TYPE_CHECKING, Any

from app.robot.adapter import RobotAdapter
from app.robot.events import EventJournal
from app.robot.sensors import sensor_frame

if TYPE_CHECKING:
    from app.models.ir import RobotIR


class CollisionError(RuntimeError):
    pass


class SimulatorRobotAdapter(RobotAdapter):
    TICK = 0.05
    RADIUS = 0.16
    MAP_LIMIT = 4.0
    MAX_SECONDS = 120.0
    MAX_STEPS = 10_000
    VELOCITY_WATCHDOG_SECONDS = 10.0

    def __init__(self, robot_id: str = "robot_01") -> None:
        self.robot_id = robot_id
        self.x = self.y = self.yaw = 0.0
        self.vx = self.vy = self.wz = 0.0
        self._body_vx = self._body_vy = 0.0
        self.speed = 0.3
        self.program_state = "online"
        self.current_block_id: str | None = None
        self.target: dict[str, float] | None = None
        self.path: list[dict[str, float]] = []
        self.trail: deque[dict[str, float]] = deque([self._point()], maxlen=500)
        self.obstacles = [
            {"x": 1.2, "y": 0.8, "width": 0.9, "height": 0.7},
            {"x": -1.5, "y": -1.3, "width": 0.7, "height": 1.0},
            {"x": 0.7, "y": -2.0, "width": 1.0, "height": 0.5},
        ]
        self.joints = [90.0, 90.0, 90.0]
        self.avoidance = False
        self.left_force = self.right_force = self.rear_force = 0.0
        self._subscribers: set[asyncio.Queue] = set()
        self._task: asyncio.Task | None = None
        self._publisher: asyncio.Task | None = None
        self._lifecycle_lock = asyncio.Lock()
        self._closed = False
        self._history: deque[dict[str, Any]] = deque(maxlen=1000)
        self._started_at: float | None = None
        self._finished_at: float | None = None
        self._steps = 0
        self._distance = 0.0
        self._collisions = 0
        self._avoidance_events = 0
        self._continuous_seconds = 0.0
        self._executed_blocks: deque[str] = deque(maxlen=100)
        self._start_position = self._point()
        self._current_run_id: str | None = None
        # Monotonic simulation incarnation: discard frames from before a reset.
        self._reset_epoch = 0
        self._sim_instance = uuid.uuid4().hex
        self.variables: dict[str, Any] = {}
        self.outputs: deque[str] = deque(maxlen=200)
        self.leds: dict[int, float] = {1: 0.0, 2: 0.0, 3: 0.0}
        self.led_breathe_periods: dict[int, float] = {}
        self._journal = EventJournal()
        self.max_loop_iterations = max(1, min(10_000, int(os.getenv("ROBOT_MAX_LOOP_ITERATIONS", "1000"))))
        self._resume = asyncio.Event()
        self._resume.set()
        self._scan_at = 0.0
        self._lidar_scan: list[dict] = []
        self._depth_grid: list[list[float]] = []

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _point(self) -> dict[str, float]:
        return {"x": round(self.x, 4), "y": round(self.y, 4)}

    def telemetry(self) -> dict[str, Any]:
        stamp = self._timestamp()
        sensors = self._sensors()
        leds = {str(led): round(50 * (1 - math.cos(2 * math.pi * time.monotonic() / self.led_breathe_periods[led])), 2)
                if led in self.led_breathe_periods else value for led, value in self.leds.items()}
        return {
            "robot_id": self.robot_id, "timestamp": stamp, "source": "simulation", "device_type": "simulator",
            "sensor_frame": sensor_frame(sensors, "simulation", stamp),
            "leds": leds, "lidar_scan": self._lidar_scan, "depth_grid": self._depth_grid,
            "run_id": self._current_run_id, "reset_epoch": self._reset_epoch,
            "sim_instance": self._sim_instance,
            "x": round(self.x, 4), "y": round(self.y, 4), "yaw": round(self.yaw, 2),
            "vx": round(self.vx, 4), "vy": round(self.vy, 4), "wz": round(self.wz, 2),
            **sensors, "battery": 100,
            "program_state": self.program_state, "current_block_id": self.current_block_id,
            "target": self.target, "path": self.path.copy(), "trail": list(self.trail),
            "obstacles": [dict(obstacle) for obstacle in self.obstacles],
            "joints": self.joints.copy(), "avoidance": self.avoidance,
        }

    def _record(self, event: str, **details: Any) -> None:
        self._history.append({
            "timestamp": self._timestamp(), "event": event, **self._point(),
            "target": self.target, "block_id": self.current_block_id, **details,
        })

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        self._journal.publish(self._subscribers, self.robot_id, event, data)

    def _ensure_publisher(self) -> None:
        if self._closed:
            raise RuntimeError("模拟器已关闭。")
        if self._publisher is None or self._publisher.done():
            self._publisher = asyncio.create_task(self._publish(), name=f"telemetry-{self.robot_id}")

    async def _publish(self) -> None:
        while True:
            self._emit("telemetry", self.telemetry())
            await asyncio.sleep(self.TICK)

    def subscribe(self) -> asyncio.Queue:
        self._ensure_publisher()
        queue: asyncio.Queue = asyncio.Queue(maxsize=20_000)
        self._subscribers.add(queue)
        queue.put_nowait({"type": "telemetry", "robot_id": self.robot_id, "data": self.telemetry()})
        self._journal.replay(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    def publish_event(self, event: str, data: dict[str, Any]) -> None:
        self._emit(event, data)

    async def start(self, ir: "RobotIR") -> None:
        async with self._lifecycle_lock:
            await self._start(ir)

    async def start_program(self, ir: "RobotIR", run_id: str | None = None) -> None:
        async with self._lifecycle_lock:
            if self._task is not None and not self._task.done():
                raise RuntimeError("机器人正在运行，请先停止当前程序。")
            self._current_run_id = run_id
            self._resume.set()
            await self._start(ir)

    async def pause(self, paused: bool) -> None:
        if self._task is None or self._task.done():
            return
        if paused:
            self._resume.clear()
            self.program_state = "paused"
        else:
            self._resume.set()
            self.program_state = "running"
        self._emit("telemetry", self.telemetry())

    async def _start(self, ir: "RobotIR") -> None:
        if self._task is not None and not self._task.done():
            raise RuntimeError("机器人正在运行，请先停止当前程序。")
        payload = ir.model_dump()
        if payload["robot_id"] != self.robot_id:
            raise ValueError("程序机器人编号与目标机器人不一致。")
        self._ensure_publisher()
        self._zero_velocity()
        self.speed = 0.3
        self.left_force = self.right_force = self.rear_force = 0.0
        self._history.clear()
        self.trail.clear()
        self.trail.append(self._point())
        self.path = []
        self.target = None
        self._executed_blocks.clear()
        self._steps = self._collisions = self._avoidance_events = 0
        self._distance = 0.0
        self._started_at = time.monotonic()
        self._finished_at = None
        self._start_position = self._point()
        self.variables.clear()
        self.outputs.clear()
        self.program_state = "running"
        self.current_block_id = payload.get("start_block_id")
        self._record("program_started")
        self._emit("program_started", {"block_id": self.current_block_id, "run_id": self._current_run_id})
        self._task = asyncio.create_task(self._run(payload["program"]), name=f"program-{self.robot_id}")

    async def _run(self, instructions: list[dict[str, Any]]) -> None:
        try:
            await self._execute(instructions)
        except asyncio.CancelledError:
            raise
        except CollisionError as exc:
            self.program_state = "error"
            self._record("program_stopped", reason="collision")
            self._emit("program_stopped", {"reason": "collision", "message": str(exc), "block_id": self.current_block_id, "run_id": self._current_run_id})
        except Exception as exc:
            self.program_state = "error"
            self._record("error", message=str(exc))
            self._emit("error", {"message": str(exc), "block_id": self.current_block_id, "run_id": self._current_run_id})
        else:
            self.program_state = "stopped"
            self._record("program_finished")
            self._emit("program_finished", {"block_id": self.current_block_id, "run_id": self._current_run_id})
            self.current_block_id = None
            self.target = None
        finally:
            self._zero_velocity()
            self._finished_at = time.monotonic()
            self._emit("telemetry", self.telemetry())

    async def stop(self) -> None:
        async with self._lifecycle_lock:
            await self._stop()

    async def _stop(self) -> None:
        self._resume.set()
        running = self._task is not None and not self._task.done()
        if running:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        self._task = None
        self._zero_velocity()
        self.led_breathe_periods.clear()
        self.leds = {1: 0.0, 2: 0.0, 3: 0.0}
        self.program_state = "stopped"
        self.target = None
        if running:
            self._record("program_stopped", reason="user")
            self._emit("program_stopped", {"reason": "user", "block_id": self.current_block_id, "run_id": self._current_run_id})
        self.current_block_id = None
        self._emit("telemetry", self.telemetry())

    async def reset(self) -> None:
        async with self._lifecycle_lock:
            await self._reset()

    async def _reset(self) -> None:
        await self._stop()
        self._reset_epoch += 1
        self._continuous_seconds = 0.0
        self.x = self.y = self.yaw = 0.0
        self._scan_at = 0
        self._lidar_scan = []
        self._depth_grid = []
        self._current_run_id = None
        self.speed = 0.3
        self.left_force = self.right_force = self.rear_force = 0.0
        self.joints = [90.0, 90.0, 90.0]
        self.avoidance = False
        self.path = []
        self.trail.clear()
        self.trail.append(self._point())
        self._history.clear()
        self._started_at = self._finished_at = None
        self._steps = self._collisions = self._avoidance_events = 0
        self._distance = 0.0
        self._executed_blocks.clear()
        self._start_position = self._point()
        self.variables.clear()
        self.outputs.clear()
        self._emit("telemetry", self.telemetry())

    async def close(self) -> None:
        async with self._lifecycle_lock:
            await self._close()

    async def _close(self) -> None:
        await self._stop()
        self._closed = True
        if self._publisher is not None:
            self._publisher.cancel()
            with suppress(asyncio.CancelledError):
                await self._publisher
        self._subscribers.clear()

    def summary(self) -> dict[str, Any]:
        end_time = self._finished_at if self._finished_at is not None else time.monotonic()
        duration = max(0.0, end_time - self._started_at) if self._started_at is not None else 0.0
        return {
            "robot_id": self.robot_id, "program_state": self.program_state,
            "duration_s": round(duration, 2), "distance_m": round(self._distance, 3),
            "start_position": self._start_position, "end_position": self._point(),
            "target": self.target, "collision_count": self._collisions,
            "avoidance_events": self._avoidance_events, "executed_steps": self._steps,
            "executed_blocks": list(self._executed_blocks),
            "outputs": list(self.outputs),
            "history_tail": list(self._history)[-60:],
        }

    def _zero_velocity(self) -> None:
        self.vx = self.vy = self.wz = 0.0
        self._body_vx = self._body_vy = 0.0
        self._continuous_seconds = 0.0

    def _world_velocity(self) -> None:
        angle = math.radians(self.yaw)
        self.vx = self._body_vx * math.cos(angle) - self._body_vy * math.sin(angle)
        self.vy = self._body_vx * math.sin(angle) + self._body_vy * math.cos(angle)

    def _guard(self) -> None:
        if self._started_at is not None and time.monotonic() - self._started_at > self.MAX_SECONDS:
            raise RuntimeError("程序超过 120 秒运行上限，已安全停止。")
        if self._steps > self.MAX_STEPS:
            raise RuntimeError("程序执行步数超过安全上限，已停止。")

    async def _execute(self, instructions: list[dict[str, Any]], depth: int = 0) -> None:
        if depth > 20:
            raise RuntimeError("程序嵌套超过安全上限。")
        for instruction in instructions:
            await self._resume.wait()
            self._steps += 1
            self._guard()
            self.current_block_id = instruction["block_id"]
            self._executed_blocks.append(self.current_block_id)
            self._record("instruction", op=instruction["op"])
            # 即使只有逻辑积木，也让停止请求有机会取消任务。
            await asyncio.sleep(0)
            op = instruction["op"]
            if op == "set_variable":
                self.variables[instruction["name"]] = self._evaluate(instruction["value"])
            elif op == "change_variable":
                name = instruction["name"]
                if name not in self.variables:
                    raise ValueError(f"变量“{name}”还没有设置。")
                current = self._ensure_number(self.variables[name], self.current_block_id)
                delta = self._ensure_number(self._evaluate(instruction["delta"]), instruction["delta"]["block_id"])
                self.variables[name] = current + delta
            elif op == "print":
                value = self._evaluate(instruction["value"])
                text = self._display_text(value)
                self.outputs.append(text)
                self._record("program_output", text=text)
                self._emit("program_output", {"text": text, "value": value, "block_id": self.current_block_id, "run_id": self._current_run_id})
            elif op == "screen_write":
                value = self._evaluate(instruction["value"])
                text = self._display_text(value)
                self._record("screen_output", text=text)
                self._emit(
                    "screen_output",
                    {
                        "text": text,
                        "value": value,
                        "block_id": self.current_block_id,
                        "run_id": self._current_run_id,
                    },
                )
            elif op == "screen_clear":
                self._record("screen_clear")
                self._emit(
                    "screen_clear",
                    {
                        "block_id": self.current_block_id,
                        "run_id": self._current_run_id,
                    },
                )
            elif op == "led_set":
                led = int(instruction["led"])
                brightness = float(instruction["brightness"])
                self.led_breathe_periods.pop(led, None)
                self.leds[led] = brightness
                self._emit("led_state", {"led": led, "brightness": brightness, "mode": "steady", "run_id": self._current_run_id})
            elif op == "led_breathe":
                led = int(instruction["led"])
                period = float(instruction["period_s"])
                self.led_breathe_periods[led] = period
                self._emit("led_state", {"led": led, "brightness": self.leds.get(led, 0.0), "mode": "breathe", "period_s": period, "run_id": self._current_run_id})
            elif op == "led_breathe_stop":
                led = int(instruction["led"])
                self.led_breathe_periods.pop(led, None)
                self._emit("led_state", {"led": led, "brightness": self.leds.get(led, 0.0), "mode": "steady", "run_id": self._current_run_id})
            elif op == "udp_send":
                value = self._evaluate(instruction["message"])
                text = self._display_text(value)

                self._record(
                    "udp_sent",
                    target_ip=instruction["target_ip"],
                    port=instruction["port"],
                    text=text,
                )

                self._emit(
                    "udp_sent",
                    {
                        "target_ip": instruction["target_ip"],
                        "port": instruction["port"],
                        "text": text,
                        "simulated": True,
                        "block_id": self.current_block_id,
                        "run_id": self._current_run_id,
                    },
                )

            elif op == "udp_receive":
                raise RuntimeError(
                    "UDP接收需要连接RDK真机运行。"
                )

            elif op == "set_speed":
                self.speed = instruction["value"]
            elif op == "move":
                angle = {"forward": 0, "backward": 180, "left": 90, "right": -90}[instruction["direction"]]
                await self._move(angle, instruction["distance_m"])
            elif op == "move_direction":
                await self._move(instruction["angle_deg"], instruction["distance_m"])
            elif op == "rotate":
                await self._turn(instruction["angle_deg"])
            elif op == "set_velocity":
                axis = instruction["axis"]
                if axis == "x":
                    self._body_vx = instruction["value"]
                elif axis == "y":
                    self._body_vy = instruction["value"]
                elif axis == "rotation":
                    self.wz = instruction["value"]
                else:
                    raise ValueError("不支持的速度轴。")
                self._world_velocity()
            elif op == "wait":
                await self._wait(instruction["seconds"], continuous=True)
            elif op == "stop":
                self._zero_velocity()
            elif op == "goto":
                await self._navigate(instruction["x"], instruction["y"])
            elif op == "home":
                await self._navigate(0.0, 0.0)
            elif op == "avoidance":
                self.avoidance = instruction["enabled"]
            elif op == "replan":
                if self.target is not None:
                    self.path = self._plan(self.target["x"], self.target["y"])
                    self._record("replan")
                else:
                    self._emit("warning", {"message": "当前没有导航目标，无需重新规划。", "block_id": self.current_block_id})
            elif op == "servo":
                self.joints[instruction["joint"] - 1] = instruction["angle_deg"]
            elif op == "servo_reset":
                self.joints = [90.0, 90.0, 90.0]
            elif op == "repeat":
                for _ in range(self._repeat_count(instruction["count"])):
                    await self._execute(instruction["body"], depth + 1)
            elif op == "until":
                iterations = 0
                while not self._ensure_boolean(self._evaluate(instruction["condition"]), instruction["condition"]["block_id"]):
                    iterations += 1
                    if iterations > self.max_loop_iterations:
                        raise RuntimeError(f"重复直到超过 {self.max_loop_iterations} 次，已安全停止。")
                    self._guard()
                    await self._execute(instruction["body"], depth + 1)
                    await asyncio.sleep(0)
            elif op == "if":
                branch = "then_body" if self._ensure_boolean(self._evaluate(instruction["condition"]), instruction["condition"]["block_id"]) else "else_body"
                await self._execute(instruction[branch], depth + 1)
            else:
                raise ValueError(f"模拟器拒绝不支持的操作：{op}")

    def _evaluate(self, expression: dict[str, Any], depth: int = 0) -> float | bool:
        if depth > 32:
            raise ValueError("表达式嵌套过深。")
        kind = expression["kind"]
        if kind in ("number", "boolean"):
            return expression["value"]
        if kind == "sensor":
            values = {**self._sensors(), "x": self.x, "y": self.y, "yaw": self.yaw}
            return values[expression["name"]]
        if kind == "not":
            return not self._evaluate(expression["operand"], depth + 1)
        if kind in ("logic", "compare"):
            left = self._evaluate(expression["left"], depth + 1)
            right = self._evaluate(expression["right"], depth + 1)
            operator = expression["operator"]
            if kind == "logic":
                if operator == "AND":
                    return bool(left and right)
                if operator == "OR":
                    return bool(left or right)
            else:
                comparisons = {"EQ": left == right, "NEQ": left != right, "LT": left < right,
                               "LTE": left <= right, "GT": left > right, "GTE": left >= right}
                if operator in comparisons:
                    return comparisons[operator]
        raise ValueError("模拟器拒绝不支持的表达式。")

    def _evaluate(self, expression: dict[str, Any], depth: int = 0) -> float | bool | str:
        if depth > 32:
            raise ValueError("表达式嵌套过深。")
        kind = expression["kind"]
        if kind in ("number", "boolean", "text"):
            return expression["value"]
        if kind == "variable":
            name = expression["name"]
            if name not in self.variables:
                raise ValueError(f"变量“{name}”还没有设置。")
            return self.variables[name]
        if kind == "sensor":
            values = {**self._sensors(), "x": self.x, "y": self.y, "yaw": self.yaw}
            return values[expression["name"]]
        if kind == "text_join":
            return "".join(self._display_text(self._evaluate(item, depth + 1)) for item in expression["items"])
        if kind == "arithmetic":
            left = self._ensure_number(self._evaluate(expression["left"], depth + 1), expression["left"]["block_id"])
            right = self._ensure_number(self._evaluate(expression["right"], depth + 1), expression["right"]["block_id"])
            operator = expression["operator"]
            if operator == "ADD":
                result = left + right
            elif operator == "MINUS":
                result = left - right
            elif operator == "MULTIPLY":
                result = left * right
            elif operator == "DIVIDE":
                if right == 0:
                    raise ValueError("除数不能为 0。")
                result = left / right
            elif operator == "POWER":
                result = left ** right
            else:
                raise ValueError("不支持的数学运算。")
            if not math.isfinite(result):
                raise ValueError("数学运算结果必须是有限数字。")
            return result
        if kind == "not":
            return not self._ensure_boolean(self._evaluate(expression["operand"], depth + 1), expression["operand"]["block_id"])
        if kind in ("logic", "compare"):
            left = self._evaluate(expression["left"], depth + 1)
            right = self._evaluate(expression["right"], depth + 1)
            operator = expression["operator"]
            if kind == "logic":
                if operator == "AND":
                    return self._ensure_boolean(left, expression["left"]["block_id"]) and self._ensure_boolean(right, expression["right"]["block_id"])
                if operator == "OR":
                    return self._ensure_boolean(left, expression["left"]["block_id"]) or self._ensure_boolean(right, expression["right"]["block_id"])
            if operator in ("EQ", "NEQ"):
                return left == right if operator == "EQ" else left != right
            left_number = self._ensure_number(left, expression["left"]["block_id"])
            right_number = self._ensure_number(right, expression["right"]["block_id"])
            comparisons = {"LT": left_number < right_number, "LTE": left_number <= right_number,
                           "GT": left_number > right_number, "GTE": left_number >= right_number}
            if operator in comparisons:
                return comparisons[operator]
        raise ValueError("模拟器拒绝不支持的表达式。")

    def _repeat_count(self, value: int | dict[str, Any]) -> int:
        raw = value if isinstance(value, int) and not isinstance(value, bool) else self._evaluate(value)
        number = self._ensure_number(raw, self.current_block_id)
        if int(number) != number or not 0 <= int(number) <= 100:
            raise ValueError("重复次数必须为 0～100 的整数。")
        return int(number)

    @staticmethod
    def _ensure_number(value: Any, block_id: str | None = None) -> float:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
            return float(value)
        raise ValueError(f"积木 {block_id or ''} 需要数字。")

    @staticmethod
    def _ensure_boolean(value: Any, block_id: str | None = None) -> bool:
        if isinstance(value, bool):
            return value
        raise ValueError(f"积木 {block_id or ''} 需要逻辑值。")

    @staticmethod
    def _display_text(value: Any) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
            number = float(value)
            return str(int(number)) if number.is_integer() else str(number)
        return str(value)

    async def _move(self, relative_angle: float, distance: float) -> None:
        self._zero_velocity()
        if distance == 0:
            return
        angle = math.radians(self.yaw + relative_angle)
        target_x = self.x + math.cos(angle) * distance
        target_y = self.y + math.sin(angle) * distance
        if self.avoidance:
            await self._navigate(target_x, target_y)
            return
        self.target = {"x": target_x, "y": target_y}
        self.path = [self._point(), dict(self.target)]
        await self._travel(target_x, target_y)
        self.target = None

    async def _travel(self, target_x: float, target_y: float) -> None:
        self._zero_velocity()
        distance = math.hypot(target_x - self.x, target_y - self.y)
        if distance < 1e-8:
            return
        direction = math.atan2(target_y - self.y, target_x - self.x) - math.radians(self.yaw)
        self._body_vx = self.speed * math.cos(direction)
        self._body_vy = self.speed * math.sin(direction)
        await self._wait(distance / self.speed)
        self._zero_velocity()

    async def _turn(self, angle: float) -> None:
        self._zero_velocity()
        if angle == 0:
            return
        self.wz = math.copysign(90.0 * self.speed, angle)
        await self._wait(abs(angle / self.wz))
        self._zero_velocity()

    async def _wait(self, seconds: float, continuous: bool = False) -> None:
        remaining = seconds
        while remaining > 1e-8:
            await self._resume.wait()
            self._guard()
            step = min(self.TICK, remaining)
            moving = bool(self._body_vx or self._body_vy or self.wz)
            if continuous and moving:
                self._continuous_seconds += step
                if self._continuous_seconds > self.VELOCITY_WATCHDOG_SECONDS + 1e-8:
                    raise RuntimeError("持续速度运行超过 10 秒保护上限，已安全停止。")
            self._advance(step)
            self._record("position")
            await asyncio.sleep(step)
            remaining -= step

    def _advance(self, seconds: float) -> None:
        # 最多每 2 厘米检查一次，避免高速移动穿过薄障碍物。
        parts = max(1, math.ceil(math.hypot(self._body_vx, self._body_vy) * seconds / 0.02))
        step = seconds / parts
        for _ in range(parts):
            self._world_velocity()
            new_x = self.x + self.vx * step
            new_y = self.y + self.vy * step
            if not self._free(new_x, new_y):
                self._collide(new_x, new_y)
            self._distance += math.hypot(new_x - self.x, new_y - self.y)
            self.x, self.y = new_x, new_y
            self.yaw = (self.yaw + self.wz * step + 180) % 360 - 180
        self._world_velocity()
        if math.hypot(self.x - self.trail[-1]["x"], self.y - self.trail[-1]["y"]) >= 0.02:
            self.trail.append(self._point())

    def _free(self, x: float, y: float, margin: float = 0.0) -> bool:
        radius = self.RADIUS + margin
        if max(abs(x), abs(y)) > self.MAP_LIMIT - radius:
            return False
        for obstacle in self.obstacles:
            nearest_x = min(max(x, obstacle["x"]), obstacle["x"] + obstacle["width"])
            nearest_y = min(max(y, obstacle["y"]), obstacle["y"] + obstacle["height"])
            if math.hypot(x - nearest_x, y - nearest_y) <= radius:
                return False
        return True

    def _collide(self, attempted_x: float, attempted_y: float) -> None:
        relative = math.atan2(attempted_y - self.y, attempted_x - self.x) - math.radians(self.yaw)
        forward, left = math.cos(relative), math.sin(relative)
        if abs(forward) >= abs(left):
            side = "front" if forward >= 0 else "rear"
        else:
            side = "left" if left >= 0 else "right"
        if side == "front":
            # 前侧没有独立力传感器，模拟前碰撞由左右支撑同时受力。
            self.left_force = self.right_force = 8.0
        else:
            setattr(self, f"{side}_force", 12.0)
        self._zero_velocity()
        self._collisions += 1
        self._record("collision", side=side)
        self._emit("collision", {"message": "检测到碰撞，机器人已停止。", "side": side,
                                 "block_id": self.current_block_id, **self._point()})
        raise CollisionError("检测到碰撞，机器人已停止；可复位后重新运行。")

    def _ray_distance(self, angle: float) -> float:
        dx, dy = math.cos(angle), math.sin(angle)
        distances = []
        for origin, direction in ((self.x, dx), (self.y, dy)):
            if abs(direction) > 1e-10:
                boundary = math.copysign(self.MAP_LIMIT, direction)
                distances.append((boundary - origin) / direction)
        for obstacle in self.obstacles:
            near, far = -math.inf, math.inf
            for origin, direction, low, high in (
                (self.x, dx, obstacle["x"], obstacle["x"] + obstacle["width"]),
                (self.y, dy, obstacle["y"], obstacle["y"] + obstacle["height"]),
            ):
                if abs(direction) < 1e-10:
                    if origin < low or origin > high:
                        far = -math.inf
                        break
                else:
                    first, second = (low - origin) / direction, (high - origin) / direction
                    near, far = max(near, min(first, second)), min(far, max(first, second))
            if far >= max(near, 0.0):
                distances.append(max(near, 0.0))
        return round(max(0.0, min(distances, default=8.0) - self.RADIUS), 3)

    def _sensors(self) -> dict[str, float]:
        yaw = math.radians(self.yaw)
        if not self._lidar_scan or time.monotonic() - self._scan_at >= .2:
            self._scan_at = time.monotonic()
            self._lidar_scan = []
            for index in range(36):
                angle = yaw + index * math.tau / 36
                distance = self._ray_distance(angle)
                self._lidar_scan.append({"x": self.x + math.cos(angle) * (distance + self.RADIUS),
                                         "y": self.y + math.sin(angle) * (distance + self.RADIUS),
                                         "distance": distance})
            # Simplified planar depth projection, not a ROS / physical camera image.
            columns = [self._ray_distance(yaw + math.radians(-40 + i * 80 / 15)) for i in range(16)]
            self._depth_grid = [
                [round(min(d, .25 / max(.001, math.sin(math.radians(20 - row * 40 / 7)))), 3)
                 for d in columns] for row in range(8)]
        return {
            "front_distance": self._ray_distance(yaw),
            "left_distance": self._ray_distance(yaw + math.pi / 2),
            "right_distance": self._ray_distance(yaw - math.pi / 2),
            "rear_distance": self._ray_distance(yaw + math.pi),
            "left_force": self.left_force, "right_force": self.right_force, "rear_force": self.rear_force,
            "lidar_distance": min(point["distance"] for point in self._lidar_scan),
            "depth_distance": min(min(row) for row in self._depth_grid),
            "contact_force": max(self.left_force, self.right_force, self.rear_force),
        }

    def _segment_free(self, start: tuple[float, float], end: tuple[float, float]) -> bool:
        distance = math.dist(start, end)
        steps = max(1, math.ceil(distance / 0.05))
        return all(self._free(start[0] + (end[0] - start[0]) * i / steps,
                              start[1] + (end[1] - start[1]) * i / steps, margin=0.03)
                   for i in range(steps + 1))

    def _plan(self, x: float, y: float) -> list[dict[str, float]]:
        start, goal = (self.x, self.y), (x, y)
        if not self._free(x, y, margin=0.03):
            raise RuntimeError("导航目标在障碍物或地图安全边界内，请修改目标坐标。")
        if self._segment_free(start, goal):
            return [self._point(), {"x": x, "y": y}]
        spacing = 0.2
        def point(node: tuple[int, int]) -> tuple[float, float]:
            return node[0] * spacing, node[1] * spacing
        def nearest(position: tuple[float, float]) -> tuple[int, int]:
            center = (round(position[0] / spacing), round(position[1] / spacing))
            candidates = [(center[0] + dx, center[1] + dy) for dx in range(-2, 3) for dy in range(-2, 3)]
            candidates.sort(key=lambda node: math.dist(position, point(node)))
            for node in candidates:
                if self._segment_free(position, point(node)):
                    return node
            raise RuntimeError("当前位置附近没有安全导航网格，请复位。")
        first, last = nearest(start), nearest(goal)
        frontier = [(0.0, first)]
        cost = {first: 0.0}
        previous: dict[tuple[int, int], tuple[int, int]] = {}
        visited: set[tuple[int, int]] = set()
        while frontier:
            _, node = heapq.heappop(frontier)
            if node in visited:
                continue
            visited.add(node)
            if node == last:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                neighbor = node[0] + dx, node[1] + dy
                if max(abs(neighbor[0]), abs(neighbor[1])) > 19:
                    continue
                next_cost = cost[node] + math.hypot(dx, dy)
                if next_cost >= cost.get(neighbor, math.inf):
                    continue
                if not self._segment_free(point(node), point(neighbor)):
                    continue
                cost[neighbor] = next_cost
                previous[neighbor] = node
                heapq.heappush(frontier, (next_cost + math.dist(neighbor, last), neighbor))
        if last not in visited:
            raise RuntimeError("没有找到安全路径，请更换目标或复位机器人。")
        nodes = [last]
        while nodes[-1] != first:
            nodes.append(previous[nodes[-1]])
        raw = [start, *(point(node) for node in reversed(nodes)), goal]
        # 合并可直达的网格段，减少转折和前端绘制点数量。
        compact = [raw[0]]
        index = 0
        while index < len(raw) - 1:
            following = len(raw) - 1
            while following > index + 1 and not self._segment_free(raw[index], raw[following]):
                following -= 1
            compact.append(raw[following])
            index = following
        return [{"x": px, "y": py} for px, py in compact]

    async def _navigate(self, x: float, y: float) -> None:
        self._zero_velocity()
        self.target = {"x": x, "y": y}
        self.path = self._plan(x, y) if self.avoidance else [self._point(), dict(self.target)]
        if self.avoidance and len(self.path) > 2:
            self._avoidance_events += 1
            self._record("avoidance", waypoints=len(self.path))
            self._emit("warning", {"message": "前方有障碍物，已规划绕行路径。", "block_id": self.current_block_id})
        for waypoint in self.path[1:]:
            await self._travel(waypoint["x"], waypoint["y"])
        self.target = None
