import asyncio
from typing import Any

from app.models.ir import RobotIR
from app.robot.rdk import RdkRobotAdapter
from app.runtime import RuntimeMonitor
from app.simulator.adapter import SimulatorRobotAdapter


# 集中管理机器人实例；区分 SIM 和 RDK 的执行路径。
# Manage robot instances while keeping SIM and RDK execution paths distinct.
class RobotManager:
    def __init__(self) -> None:
        self.robots = {f"robot_{i:02}": RdkRobotAdapter(f"robot_{i:02}") for i in range(1, 5)}
        self.robots["robot_sim_01"] = SimulatorRobotAdapter("robot_sim_01")
        self.selected_robot_id = "robot_01"
        self.runtime = RuntimeMonitor()
        self.target = "SIM"
        self._run_lock = asyncio.Lock()

    def get_robot(self, robot_id: str):
        try:
            return self.robots[robot_id]
        except KeyError as exc:
            raise KeyError("机器人不存在。") from exc

    def list_robots(self) -> list[dict[str, Any]]:
        return [robot.telemetry() for robot in self.robots.values()]

    def select_robot_id(self, robot_id: str) -> None:
        if robot_id not in {"robot_01", "robot_02", "robot_03", "robot_04"}:
            raise RuntimeError("Selected robot ID is invalid")
        if robot_id == self.selected_robot_id:
            return
        for candidate in self.robots.values():
            if isinstance(candidate, RdkRobotAdapter) and (
                candidate.telemetry()["program_state"] in ("running", "paused", "stopping")
                or candidate.stop_pending
            ):
                raise RuntimeError("Cannot switch robot until all RDK programs have stopped")
        self.selected_robot_id = robot_id

    def select_target(self, target: str) -> None:
        if target not in ("SIM", "RDK"):
            raise RuntimeError("运行目标必须明确选择 SIM 或 RDK。")
        for robot in self.robots.values():
            other = ("RDK" if isinstance(robot, RdkRobotAdapter) else "SIM") != target
            if other and (robot.telemetry()["program_state"] in ("running", "paused", "stopping")
                          or getattr(robot, "stop_pending", False)):
                raise RuntimeError("切换目标前必须停止当前程序并等待停车确认。")
        self.target = target

    async def start_program(self, robot_id: str, program: RobotIR, target: str | None = None) -> str:
        async with self._run_lock:
            return await self._start_program(robot_id, program, target)

    async def _start_program(self, robot_id: str, program: RobotIR, target: str | None) -> str:
        robot = self.get_robot(robot_id)
        expected = "RDK" if isinstance(robot, RdkRobotAdapter) else "SIM"
        if target is None and expected == "SIM":
            target = "SIM"
        if target != expected:
            raise RuntimeError("运行目标与设备不一致；实机请求必须明确指定 target=RDK。")
        self.select_target(target)
        if expected == "RDK" and robot_id != self.selected_robot_id:
            raise RuntimeError("Robot does not match this PC selected robot")
        if expected == "RDK" and not robot.online:
            raise RuntimeError("RDK离线：尚无 Agent 注册，SIM 仍可使用。")
        if robot.telemetry()["program_state"] in ("running", "paused", "stopping"):
            raise RuntimeError("程序正在运行，请先停止。")
        session = self.runtime.start_run(robot_id, program, robot)
        session.target = target
        try:
            await robot.start_program(program, session.run_id)
        except Exception:
            self.runtime.cancel_run(robot_id, robot)
            raise
        return session.run_id

    async def stop_robot(self, robot_id: str) -> None:
        await self.get_robot(robot_id).stop()

    def subscribe(self, robot_id: str) -> asyncio.Queue:
        return self.get_robot(robot_id).subscribe()

    def unsubscribe(self, robot_id: str, queue: asyncio.Queue) -> None:
        self.get_robot(robot_id).unsubscribe(queue)

    async def register_device(self, robot_id: str, websocket, data: dict[str, Any]) -> RdkRobotAdapter:
        robot = self.get_robot(robot_id)
        if not isinstance(robot, RdkRobotAdapter):
            raise ValueError("该机器人不是RDK设备。")
        await robot.attach(websocket, data)
        return robot

    async def disconnect_device(self, robot_id: str, websocket) -> None:
        robot = self.get_robot(robot_id)
        if isinstance(robot, RdkRobotAdapter):
            await robot.detach(websocket)

    async def shutdown(self) -> None:
        await self.runtime.shutdown()
        await asyncio.gather(*(robot.shutdown() for robot in self.robots.values()))
