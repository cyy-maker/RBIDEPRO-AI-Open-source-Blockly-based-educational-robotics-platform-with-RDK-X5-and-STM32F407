import asyncio
from contextlib import suppress
from typing import Any

from app.models.ir import RobotIR
from app.robot.adapter import RobotAdapter
from app.robot.events import EventJournal
from app.robot.sensors import hardware_frame, refresh_frame, sensor_frame, timestamp


# 仅维护实机连接与遥测；仿真拥有独立适配器及状态。
# Physical-device state and connection only; simulation owns a separate adapter.
class RdkRobotAdapter(RobotAdapter):
    """Physical endpoint only. SIM owns a separate adapter, identity and cache."""
    def __init__(self, robot_id: str) -> None:
        self.robot_id = robot_id
        self.device_type = "rdk_x5"
        self.agent_version = self.last_seen = None
        self._websocket = None
        self._send_lock = asyncio.Lock()
        self._subscribers: set[asyncio.Queue] = set()
        self._current_run_id = None
        self._journal = EventJournal()
        self._device_sequences: set[tuple] = set()
        self.stop_pending = False
        self._revision = 0
        self._changed_at = timestamp()
        self._telemetry = self._default_telemetry("offline")

    @property
    def online(self):
        return self._websocket is not None

    # 返回实机传感器状态时须考虑连接与数据新鲜度。
    # Expose sensor state together with connection and freshness information.
    def telemetry(self) -> dict[str, Any]:
        frame = refresh_frame(self._telemetry["sensor_frame"], self.online)
        return {**self._telemetry, **{k: v["value"] for k, v in frame["values"].items()},
                "source": "hardware", "sensor_frame": frame, "device_type": self.device_type,
                "agent_version": self.agent_version, "last_seen": self.last_seen,
                "stop_pending": self.stop_pending,
                "wheel_feedback": self._public_wheel_feedback(),
                "connection": {"online": self.online, "revision": self._revision,
                               "updated_at": self._changed_at}}

    def _public_wheel_feedback(self):
        feedback = self._telemetry.get('wheel_feedback')
        if not isinstance(feedback, dict):
            return {'source': 'can_passive_no_firmware', 'status': 'not_connected',
                    'valid': False, 'counts_20ms': [None]*4, 'rpm': [None]*4,
                    'fk': None, 'rx_count': 0, 'updated_at': None, 'age_seconds': None,
                    'command_pwm': [None]*4, 'command_rx_count': 0,
                    'command_age_seconds': None, 'command_rpm_estimate': [None]*4,
                    'command_fk_estimate': None, 'encoder_protocol_verified': False}
        if self.online:
            return dict(feedback)
        return {**feedback, 'status': 'offline', 'valid': False,
                'counts_20ms': [None]*4, 'rpm': [None]*4, 'fk': None,
                'command_pwm': [None]*4, 'command_rpm_estimate': [None]*4,
                'command_fk_estimate': None}

    async def start(self, ir: RobotIR):
        await self.start_program(ir)

    async def start_program(self, ir: RobotIR, run_id=None):
        if not self.online:
            raise RuntimeError("RDK离线：未收到 Agent 注册，请选择 SIM 或现场连接设备。")
        if self.stop_pending or self._telemetry["program_state"] in ("running", "stopping"):
            raise RuntimeError("机器人正在运行或等待停车确认，请先停止。")
        self._current_run_id = run_id
        self._device_sequences.clear()
        self._journal.outputs.clear()
        self._patch_telemetry(program_state="running", current_block_id=ir.start_block_id, run_id=run_id)
        await self._send({"type": "run_program", "data": {
            "robot_id": self.robot_id, "run_id": run_id, "program": ir.model_dump(), "target": "RDK"}})

    async def stop(self):
        if not self.online:
            raise RuntimeError("RDK离线，无法确认实机停车；请现场核验 Agent 断线保护。")
        self.stop_pending = True
        self._patch_telemetry(program_state="stopping")
        await self._send({"type": "stop", "data": {"robot_id": self.robot_id, "run_id": self._current_run_id}})

    async def reset(self):
        await self.stop()

    def summary(self):
        return self.telemetry()

    def subscribe(self):
        queue = asyncio.Queue(maxsize=20_000)
        self._subscribers.add(queue)
        queue.put_nowait({"type": "telemetry", "robot_id": self.robot_id, "data": self.telemetry()})
        self._journal.replay(queue)
        return queue

    def unsubscribe(self, queue):
        self._subscribers.discard(queue)

    def publish_event(self, event, data):
        self._journal.publish(self._subscribers, self.robot_id, event, data)

    async def close(self):
        if self._websocket is not None:
            with suppress(Exception):
                await self._websocket.close()
        self._websocket = None
        self._subscribers.clear()

    async def attach(self, websocket, data):
        if self.online:
            raise ValueError("已有 Agent 注册；禁止自动接管现有连接。")
        self._websocket = websocket
        self.device_type = str(data.get("device_type", "rdk_x5"))
        self.agent_version = str(data.get("agent_version", "unknown"))
        self.last_seen = timestamp()
        self._revision += 1
        self._changed_at = self.last_seen
        self._telemetry = self._default_telemetry("online")
        self._patch_telemetry(program_state="stopping" if self.stop_pending else "online")

    async def detach(self, websocket):
        if websocket is not self._websocket:
            return
        active = self._telemetry["program_state"] in ("running", "stopping")
        self._websocket = None
        self._revision += 1
        self._changed_at = timestamp()
        if active:
            self.stop_pending = True
            self.publish_event("program_stopped", {"robot_id": self.robot_id,
                "run_id": self._current_run_id, "reason": "disconnect",
                "message": "连接断开，Agent 应执行本地停车；未收到硬件确认。"})
        self._patch_telemetry(vx=0.0, vy=0.0, wz=0.0, program_state="offline", current_block_id=None)

    def heartbeat(self):
        self.last_seen = timestamp()

    def receive_device_event(self, event):
        kind = event.get("type")
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        if data.get("robot_id") != self.robot_id:
            return
        self.last_seen = timestamp()
        run_id = data.get("run_id")
        if kind != "telemetry" and run_id != self._current_run_id:
            return
        if kind == "telemetry":
            normalized = self._normalize_telemetry(data)
            if self.stop_pending:
                normalized["program_state"] = "stopping"
            elif self._current_run_id and run_id != self._current_run_id:
                for key in ("program_state", "run_id", "current_block_id"):
                    normalized[key] = self._telemetry.get(key)
            self._telemetry = normalized
            self.publish_event("telemetry", self.telemetry())
            return
        if kind == "program_output" and isinstance(data.get("seq"), int):
            key = (run_id, data["seq"])
            if key in self._device_sequences:
                return
            self._device_sequences.add(key)
        if kind == "program_started" and not self.stop_pending:
            self._patch_telemetry(program_state="running", current_block_id=data.get("current_block_id"), run_id=run_id)
        elif kind in ("program_finished", "program_stopped"):
            if kind == "program_stopped":
                self.stop_pending = False
            self._patch_telemetry(vx=0.0, vy=0.0, wz=0.0,
                program_state="stopping" if self.stop_pending else "stopped",
                current_block_id=data.get("current_block_id"), run_id=run_id)
        elif kind == "error":
            self._patch_telemetry(program_state="error", current_block_id=data.get("current_block_id"))
        if isinstance(kind, str):
            self.publish_event(kind, data)

    async def _send(self, message):
        async with self._send_lock:
            if self._websocket is None:
                raise RuntimeError("RDK离线。")
            await self._websocket.send_json(message)

    def _patch_telemetry(self, **values):
        self._telemetry.update(values)
        self._telemetry["timestamp"] = timestamp()
        self.publish_event("telemetry", self.telemetry())

    def _normalize_telemetry(self, data):
        current = self._default_telemetry("online")
        for key in current:
            if key in data and key != "sensor_frame":
                current[key] = data[key]
        current["robot_id"] = self.robot_id
        current["sensor_frame"] = hardware_frame(data, self._telemetry.get("sensor_frame"))
        current["timestamp"] = timestamp()  # Receiver time for local browser ordering.
        current["tof_clock_fix"] = "V10_TOF_MONOTONIC_1"
        if isinstance(data.get("wheel_feedback"), dict):
            current["wheel_feedback"] = data["wheel_feedback"]
        for raw in ("front_depth_mm", "left_tof_mm", "right_tof_mm", "rear_tof_mm", "tof_valid_mask",
                    "tof_can_rx", "tof_can_diag", "tof_can_seq", "tof_can_age_seconds"):
            if raw in data:
                current[raw] = data[raw]
        return current

    def _default_telemetry(self, state):
        return {
            "robot_id": self.robot_id, "run_id": self._current_run_id, "timestamp": timestamp(),
            "x": 0.0, "y": 0.0, "yaw": 0.0, "vx": 0.0, "vy": 0.0, "wz": 0.0,
            "sensor_frame": sensor_frame({}, "hardware"), "battery": None, "wheel_feedback": None,
            "program_state": state, "current_block_id": None, "target": None, "path": [], "trail": [],
            "obstacles": [], "joints": [], "avoidance": False,
        }
