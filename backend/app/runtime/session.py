from __future__ import annotations

import math
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any


OBSTACLE_TOO_CLOSE_M = 0.18
STUCK_SECONDS = 2.0
STUCK_MOVEMENT_M = 0.03
NO_PROGRESS_SECONDS = 3.0
NO_PROGRESS_DELTA_M = 0.05
EXCESSIVE_ROTATION_SECONDS = 3.0
EXCESSIVE_ROTATION_DPS = 120.0
PROGRAM_TIMEOUT_SECONDS = 60.0
WINDOW_SECONDS = 10.0


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunSession:
    def __init__(self, robot_id: str, program: dict[str, Any]) -> None:
        self.run_id = str(uuid.uuid4())
        self.robot_id = robot_id
        self.target = "SIM" if robot_id == "robot_sim_01" else "RDK"
        self.started_at = now_iso()
        self.finished_at: str | None = None
        self._started_mono = time.monotonic()
        self.program = program
        self.current_block_id: str | None = program.get("start_block_id")
        self.sample_count = 0
        self.start_position: dict[str, float] | None = None
        self.current_position: dict[str, float] | None = None
        self.target_position: dict[str, float] | None = None
        self.distance_traveled = 0.0
        self.collision_count = 0
        self.warning_count = 0
        self.minimum_front_distance = math.inf
        self.minimum_left_distance = math.inf
        self.minimum_right_distance = math.inf
        self.minimum_rear_distance = math.inf
        self.max_left_force = 0.0
        self.max_right_force = 0.0
        self.max_rear_force = 0.0
        self.stuck_duration = 0.0
        self.program_state = "running"
        self.stopped_by_user = False
        self.ai_calls = 0
        self.ai_status = "idle"
        self.last_ai_at: dict[str, float] = {}
        self.detected: set[str] = set()
        self._window: deque[dict[str, Any]] = deque()
        self._last_position: dict[str, float] | None = None
        self.events: deque[dict[str, Any]] = deque(maxlen=20)

    @property
    def duration_s(self) -> float:
        return max(0.0, time.monotonic() - self._started_mono)

    def finish(self, state: str, stopped_by_user: bool = False) -> None:
        self.finished_at = now_iso()
        self.program_state = state
        self.stopped_by_user = stopped_by_user

    def add_event(self, event: dict[str, Any]) -> list[dict[str, Any]]:
        event_type = event.get("type")
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        triggers: list[dict[str, Any]] = []
        if event_type == "telemetry":
            triggers.extend(self.add_telemetry(data))
        elif event_type == "collision":
            self.collision_count += 1
            triggers.append(self._trigger("COLLISION", data.get("block_id"), "检测到机器人发生碰撞。"))
        elif event_type == "warning":
            self.warning_count += 1
        elif event_type == "error":
            message = str(data.get("message", "运行出现错误。"))
            trigger_type = "PROGRAM_TIMEOUT" if "超过" in message or "上限" in message else "ERROR"
            triggers.append(self._trigger(trigger_type, data.get("block_id"), message))
            self.finish("error")
        elif event_type == "program_finished":
            self.finish("finished")
            if not self.detected:
                triggers.append(self._trigger("FINISHED", data.get("block_id"), "程序运行结束。"))
        elif event_type == "program_stopped":
            reason = data.get("reason")
            self.finish("stopped", stopped_by_user=reason == "user")
            if reason != "user":
                triggers.append(self._trigger("PROGRAM_STOPPED", data.get("block_id"), str(data.get("message", "程序已停止。"))))
        return triggers

    def add_telemetry(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        self.sample_count += 1
        self.current_block_id = data.get("current_block_id")
        self.program_state = str(data.get("program_state", self.program_state))
        position = {"x": self._number(data.get("x"), 0.0), "y": self._number(data.get("y"), 0.0), "yaw": self._number(data.get("yaw"), 0.0)}
        if self.start_position is None:
            self.start_position = dict(position)
        if self._last_position is not None:
            self.distance_traveled += math.dist((position["x"], position["y"]), (self._last_position["x"], self._last_position["y"]))
        self._last_position = dict(position)
        self.current_position = dict(position)
        target = data.get("target")
        self.target_position = dict(target) if isinstance(target, dict) and "x" in target and "y" in target else None
        self.minimum_front_distance = min(self.minimum_front_distance, self._number(data.get("front_distance"), math.inf))
        self.minimum_left_distance = min(self.minimum_left_distance, self._number(data.get("left_distance"), math.inf))
        self.minimum_right_distance = min(self.minimum_right_distance, self._number(data.get("right_distance"), math.inf))
        self.minimum_rear_distance = min(self.minimum_rear_distance, self._number(data.get("rear_distance"), math.inf))
        self.max_left_force = max(self.max_left_force, abs(self._number(data.get("left_force"), 0.0)))
        self.max_right_force = max(self.max_right_force, abs(self._number(data.get("right_force"), 0.0)))
        self.max_rear_force = max(self.max_rear_force, abs(self._number(data.get("rear_force"), 0.0)))
        timestamp = time.monotonic()
        target_distance = None
        if self.target_position:
            target_distance = math.dist((position["x"], position["y"]), (self.target_position["x"], self.target_position["y"]))
        self._window.append({"t": timestamp, "x": position["x"], "y": position["y"], "yaw": position["yaw"],
                             "target_distance": target_distance, "wz": abs(self._number(data.get("wz"), 0.0)),
                             "block_id": self.current_block_id})
        while self._window and timestamp - self._window[0]["t"] > WINDOW_SECONDS:
            self._window.popleft()
        return self.detect()

    def detect(self) -> list[dict[str, Any]]:
        triggers: list[dict[str, Any]] = []
        min_distance = min(self.minimum_front_distance, self.minimum_left_distance, self.minimum_right_distance, self.minimum_rear_distance)
        max_force = max(self.max_left_force, self.max_right_force, self.max_rear_force)
        if max_force > 0:
            self.collision_count = max(self.collision_count, 1)
            triggers.append(self._trigger("COLLISION", self.current_block_id, "力传感器检测到碰撞。"))
        if self.collision_count >= 2:
            triggers.append(self._trigger("REPEATED_COLLISION", self.current_block_id, "短时间内出现多次碰撞。"))
        if min_distance < OBSTACLE_TOO_CLOSE_M:
            triggers.append(self._trigger("OBSTACLE_TOO_CLOSE", self.current_block_id, "机器人距离障碍物过近。"))
        if self.duration_s > PROGRAM_TIMEOUT_SECONDS:
            triggers.append(self._trigger("PROGRAM_TIMEOUT", self.current_block_id, "程序运行超过合理时长。"))
        window = list(self._window)
        if len(window) >= 2 and window[-1]["t"] - window[0]["t"] >= STUCK_SECONDS:
            movement = math.dist((window[0]["x"], window[0]["y"]), (window[-1]["x"], window[-1]["y"]))
            if self.target_position and movement < STUCK_MOVEMENT_M:
                self.stuck_duration = max(self.stuck_duration, window[-1]["t"] - window[0]["t"])
                triggers.append(self._trigger("STUCK", window[-1]["block_id"], "机器人疑似卡住，位置变化很小。"))
        recent_target = [item for item in window if item["target_distance"] is not None]
        if len(recent_target) >= 2 and recent_target[-1]["t"] - recent_target[0]["t"] >= NO_PROGRESS_SECONDS:
            if recent_target[0]["target_distance"] - recent_target[-1]["target_distance"] < NO_PROGRESS_DELTA_M:
                triggers.append(self._trigger("NO_PROGRESS", recent_target[-1]["block_id"], "机器人距离目标没有明显减少。"))
        rotating = [item for item in window if item["wz"] >= EXCESSIVE_ROTATION_DPS]
        if rotating and rotating[-1]["t"] - rotating[0]["t"] >= EXCESSIVE_ROTATION_SECONDS:
            triggers.append(self._trigger("EXCESSIVE_ROTATION", rotating[-1]["block_id"], "机器人持续快速旋转。"))
        fresh = []
        for trigger in triggers:
            if trigger["type"] not in self.detected:
                self.detected.add(trigger["type"])
                self.events.append(trigger)
                fresh.append(trigger)
        return fresh

    def can_call_ai(self, trigger_type: str, cooldown_seconds: float, max_calls: int) -> bool:
        if self.ai_calls >= max_calls:
            return False
        last = self.last_ai_at.get(trigger_type)
        return last is None or time.monotonic() - last >= cooldown_seconds

    def mark_ai_started(self, trigger_type: str) -> None:
        self.ai_calls += 1
        self.ai_status = "running"
        self.last_ai_at[trigger_type] = time.monotonic()

    def mark_ai_finished(self) -> None:
        self.ai_status = "done"

    def ai_limited(self, max_calls: int) -> bool:
        return self.ai_calls >= max_calls

    def _trigger(self, trigger_type: str, block_id: Any, message: str) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "robot_id": self.robot_id,
            "target": self.target,
            "type": trigger_type,
            "block_id": block_id if isinstance(block_id, str) else None,
            "message": message,
        }

    def summary(self, trigger: dict[str, Any]) -> dict[str, Any]:
        start = self.start_position or {"x": 0.0, "y": 0.0, "yaw": 0.0}
        end = self.current_position or start
        return {
            "run_id": self.run_id,
            "robot_id": self.robot_id,
            "duration_s": round(self.duration_s, 2),
            "program": self.program.get("program", []),
            "summary": {
                "distance_traveled_m": round(self.distance_traveled, 3),
                "start": start,
                "end": end,
                "target": self.target_position,
                "sample_count": self.sample_count,
                "collision_count": self.collision_count,
                "warning_count": self.warning_count,
                "min_distance_m": {
                    "front": self._finite(self.minimum_front_distance),
                    "left": self._finite(self.minimum_left_distance),
                    "right": self._finite(self.minimum_right_distance),
                    "rear": self._finite(self.minimum_rear_distance),
                },
                "max_force": {"left": self.max_left_force, "right": self.max_right_force, "rear": self.max_rear_force},
                "stuck_duration_s": round(self.stuck_duration, 2),
                "program_state": self.program_state,
                "stopped_by_user": self.stopped_by_user,
                "ai_calls": self.ai_calls,
            },
            "trigger": trigger,
            "recent_events": list(self.events)[-8:],
        }

    @staticmethod
    def _finite(value: float) -> float | None:
        return round(value, 3) if math.isfinite(value) else None

    @staticmethod
    def _number(value: Any, default: float) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return default
        return number if math.isfinite(number) else default
