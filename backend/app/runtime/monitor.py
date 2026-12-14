from __future__ import annotations

import asyncio
import os
from contextlib import suppress
from typing import TYPE_CHECKING

from app.models.ir import RobotIR
from app.runtime.analyzer import analyze_runtime
from app.runtime.session import RunSession

if TYPE_CHECKING:
    from app.robot.adapter import RobotAdapter


def _float_env(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        return value if value >= 0 else default
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return value if value >= 0 else default
    except ValueError:
        return default


class RuntimeMonitor:
    def __init__(self) -> None:
        self.sessions: dict[str, RunSession] = {}
        self.current_by_robot: dict[str, str] = {}
        self._queues: dict[str, asyncio.Queue] = {}
        self._listeners: dict[str, asyncio.Task] = {}
        self._analysis_tasks: set[asyncio.Task] = set()

    @property
    def cooldown_seconds(self) -> float:
        return _float_env("RUNTIME_AI_COOLDOWN_SECONDS", 30.0)

    @property
    def max_calls_per_run(self) -> int:
        return _int_env("MAX_RUNTIME_AI_CALLS_PER_RUN", 3)

    def start_run(self, robot_id: str, program: RobotIR, robot: "RobotAdapter") -> RunSession:
        self._stop_listener(robot_id, robot)
        session = RunSession(robot_id, program.model_dump())
        self.sessions[session.run_id] = session
        self.current_by_robot[robot_id] = session.run_id
        queue = robot.subscribe()
        self._queues[robot_id] = queue
        self._listeners[robot_id] = asyncio.create_task(self._listen(session.run_id, robot, queue), name=f"runtime-{robot_id}")
        robot.publish_event("runtime_event", {"run_id": session.run_id, "type": "RUN_STARTED", "robot_id": robot_id})
        return session

    def cancel_run(self, robot_id: str, robot: "RobotAdapter") -> None:
        self._stop_listener(robot_id, robot)
        self.current_by_robot.pop(robot_id, None)

    async def shutdown(self) -> None:
        for task in list(self._listeners.values()) + list(self._analysis_tasks):
            task.cancel()
        for task in list(self._listeners.values()) + list(self._analysis_tasks):
            with suppress(asyncio.CancelledError):
                await task
        self._listeners.clear()
        self._analysis_tasks.clear()
        self._queues.clear()

    async def _listen(self, run_id: str, robot: "RobotAdapter", queue: asyncio.Queue) -> None:
        session = self.sessions[run_id]
        try:
            while True:
                event = await queue.get()
                if event.get("type") == "runtime_event":
                    continue
                for trigger in session.add_event(event):
                    robot.publish_event("runtime_event", trigger)
                    if trigger["type"] != "FINISHED" or not session.stopped_by_user:
                        self._maybe_analyze(session, robot, trigger)
                if session.finished_at:
                    await asyncio.sleep(0.1)
                    return
        finally:
            self._stop_listener(session.robot_id, robot, current_task=asyncio.current_task())

    def _maybe_analyze(self, session: RunSession, robot: "RobotAdapter", trigger: dict) -> None:
        if not session.can_call_ai(trigger["type"], self.cooldown_seconds, self.max_calls_per_run):
            return
        session.mark_ai_started(trigger["type"])
        robot.publish_event("runtime_analysis_started", {"run_id": session.run_id, "robot_id": session.robot_id, "trigger": trigger})
        task = asyncio.create_task(self._analyze_and_emit(session, robot, trigger), name=f"runtime-ai-{session.run_id}")
        self._analysis_tasks.add(task)
        task.add_done_callback(self._analysis_tasks.discard)

    async def _analyze_and_emit(self, session: RunSession, robot: "RobotAdapter", trigger: dict) -> None:
        try:
            result = await analyze_runtime(session.summary(trigger))
            session.mark_ai_finished()
            robot.publish_event("runtime_analysis", result.model_dump())
        except Exception:
            # 运行诊断不能影响机器人控制与 WebSocket。
            session.mark_ai_finished()

    def _stop_listener(self, robot_id: str, robot: "RobotAdapter", current_task: asyncio.Task | None = None) -> None:
        queue = self._queues.pop(robot_id, None)
        if queue is not None:
            robot.unsubscribe(queue)
        task = self._listeners.pop(robot_id, None)
        if task is not None and task is not current_task:
            task.cancel()
