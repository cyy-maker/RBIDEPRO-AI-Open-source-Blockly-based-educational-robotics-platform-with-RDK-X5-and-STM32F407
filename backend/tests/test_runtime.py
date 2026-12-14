import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.ir import RobotIR
from app.runtime import analyzer as runtime_analyzer
from app.runtime.analyzer import analyze_runtime
from app.runtime.monitor import RuntimeMonitor
from app.runtime.schemas import RuntimeAnalysisResponse
from app.runtime.session import RunSession


def robot_ir(*instructions):
    return {
        "version": 1,
        "robot_id": "robot_01",
        "start_block_id": "start",
        "program": [{"block_id": f"block-{index}", **instruction} for index, instruction in enumerate(instructions)],
    }


def program(*instructions):
    return RobotIR.model_validate(robot_ir(*instructions))


def run(awaitable):
    return asyncio.run(awaitable)


class FakeRobot:
    def __init__(self):
        self.queue: asyncio.Queue | None = None
        self.published = []
        self.unsubscribed = False

    def subscribe(self):
        self.queue = asyncio.Queue()
        return self.queue

    def unsubscribe(self, queue):
        self.unsubscribed = True

    def publish_event(self, event, data):
        self.published.append({"type": event, "data": data})


def telemetry(**overrides):
    data = {
        "robot_id": "robot_01", "x": 0.0, "y": 0.0, "yaw": 0.0,
        "vx": 0.0, "vy": 0.0, "wz": 0.0,
        "front_distance": 3.0, "left_distance": 3.0, "right_distance": 3.0, "rear_distance": 3.0,
        "left_force": 0.0, "right_force": 0.0, "rear_force": 0.0,
        "program_state": "running", "current_block_id": "block-0", "target": None,
    }
    data.update(overrides)
    return data


def test_run_session_creation_and_telemetry_aggregation():
    session = RunSession("robot_01", robot_ir({"op": "stop"}))
    assert session.run_id
    triggers = session.add_telemetry(telemetry(x=0.0, y=0.0, front_distance=1.2))
    assert triggers == []
    session.add_telemetry(telemetry(x=0.3, y=0.4, front_distance=0.5, left_force=4.0))
    assert session.sample_count == 2
    assert session.distance_traveled == pytest.approx(0.5)
    assert session.minimum_front_distance == pytest.approx(0.5)
    assert session.max_left_force == pytest.approx(4.0)


def test_collision_and_stuck_detection():
    session = RunSession("robot_01", robot_ir({"op": "move", "direction": "forward", "distance_m": 1.0}))
    collision = session.add_event({"type": "collision", "data": {"block_id": "block-0"}})
    assert collision[0]["type"] == "COLLISION"
    assert session.collision_count == 1

    now = time.monotonic()
    session.target_position = {"x": 1.0, "y": 0.0}
    session._window.clear()
    session._window.extend([
        {"t": now - 2.2, "x": 0.0, "y": 0.0, "yaw": 0.0, "target_distance": 1.0, "wz": 0.0, "block_id": "block-0"},
        {"t": now, "x": 0.01, "y": 0.0, "yaw": 0.0, "target_distance": 0.99, "wz": 0.0, "block_id": "block-0"},
    ])
    stuck = session.detect()
    assert any(item["type"] == "STUCK" for item in stuck)


def test_ai_cooldown_and_max_calls(monkeypatch):
    monkeypatch.setenv("RUNTIME_AI_COOLDOWN_SECONDS", "30")
    monkeypatch.setenv("MAX_RUNTIME_AI_CALLS_PER_RUN", "2")
    monitor = RuntimeMonitor()
    session = RunSession("robot_01", robot_ir({"op": "stop"}))
    assert session.can_call_ai("COLLISION", monitor.cooldown_seconds, monitor.max_calls_per_run)
    session.mark_ai_started("COLLISION")
    assert not session.can_call_ai("COLLISION", monitor.cooldown_seconds, monitor.max_calls_per_run)
    session.mark_ai_started("FINISHED")
    assert session.ai_limited(monitor.max_calls_per_run)
    assert not session.can_call_ai("STUCK", monitor.cooldown_seconds, monitor.max_calls_per_run)


def test_finished_triggers_runtime_analysis_and_user_stop_does_not(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    async def scenario():
        monitor = RuntimeMonitor()
        robot = FakeRobot()
        session = monitor.start_run("robot_01", program({"op": "stop"}), robot)
        await robot.queue.put({"type": "telemetry", "data": telemetry()})
        await robot.queue.put({"type": "program_finished", "data": {"block_id": "block-0"}})
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and not any(item["type"] == "runtime_analysis" for item in robot.published):
            await asyncio.sleep(0.01)
        assert any(item["type"] == "runtime_analysis_started" for item in robot.published)
        analysis = next(item for item in robot.published if item["type"] == "runtime_analysis")
        assert analysis["data"]["run_id"] == session.run_id
        await monitor.shutdown()

        monitor = RuntimeMonitor()
        robot = FakeRobot()
        monitor.start_run("robot_01", program({"op": "wait", "seconds": 1.0}), robot)
        await robot.queue.put({"type": "program_stopped", "data": {"reason": "user", "block_id": "block-0"}})
        await asyncio.sleep(0.1)
        assert not any(item["type"] == "runtime_analysis_started" for item in robot.published)
        await monitor.shutdown()

    run(scenario())


class FakeResponse:
    def __init__(self, content, status_error=False):
        self.content = content
        self.status_error = status_error
        self.status_code = 500 if status_error else 200

    def raise_for_status(self):
        if self.status_error:
            raise httpx.HTTPStatusError("bad status", request=httpx.Request("POST", "https://example.test"), response=httpx.Response(self.status_code))

    def json(self):
        return {"choices": [{"message": {"content": self.content}}]}


class FakeAsyncClient:
    response = FakeResponse('{"status":"normal","summary":"运行正常","diagnosis":[]}')
    error: Exception | None = None
    requests = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, headers, json):
        type(self).requests.append({"url": url, "headers": headers, "json": json})
        if self.error:
            raise self.error
        return self.response


def runtime_summary(trigger_type="FINISHED"):
    session = RunSession("robot_01", robot_ir({"op": "move", "direction": "forward", "distance_m": 1.0}))
    session.add_telemetry(telemetry())
    return session.summary({"run_id": session.run_id, "robot_id": "robot_01", "type": trigger_type, "block_id": "block-0", "message": "done"})


def test_runtime_ai_no_key_and_failure_fallback(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    local = run(analyze_runtime(runtime_summary("COLLISION")))
    assert local.source == "local"
    assert local.run_id

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(runtime_analyzer.httpx, "AsyncClient", FakeAsyncClient)
    FakeAsyncClient.error = httpx.ConnectTimeout("timeout")
    failed = run(analyze_runtime(runtime_summary("FINISHED")))
    assert failed.source == "local"
    assert failed.summary == "AI服务暂时不可用，已切换至本地运行诊断。"


def test_runtime_ai_deepseek_payload_and_block_id(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(runtime_analyzer.httpx, "AsyncClient", FakeAsyncClient)
    FakeAsyncClient.error = None
    FakeAsyncClient.requests = []
    FakeAsyncClient.response = FakeResponse(
        '{"status":"warning","summary":"接近障碍物","diagnosis":[{"severity":"warning","type":"path","block_id":"block-0","message":"距离偏近","reason":"运行摘要显示距离较小","suggestion":"减少前进距离"}]}'
    )
    result = run(analyze_runtime(runtime_summary("OBSTACLE_TOO_CLOSE")))
    assert result.source == "deepseek"
    assert result.model == "deepseek-v4-flash"
    assert result.diagnosis[0].block_id == "block-0"
    request = FakeAsyncClient.requests[0]["json"]
    assert request["thinking"] == {"type": "disabled"}
    assert request["response_format"] == {"type": "json_object"}
    content = request["messages"][1]["content"]
    assert "telemetry" not in content.lower()
    assert "program" in content


def test_runtime_analysis_websocket_message_format(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/robots/robot_sim_01", headers={"origin": "http://127.0.0.1:5173"}) as ws:
            ws.receive_json()
            payload = robot_ir({"op": "set_speed", "value": 1.0}, {"op": "stop"})
            payload["robot_id"] = "robot_sim_01"
            response = client.post("/api/program/run", json=payload)
            assert response.status_code == 200
            run_id = response.json()["run_id"]
            seen = []
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                event = ws.receive_json()
                seen.append(event["type"])
                if event["type"] == "runtime_analysis":
                    assert event["data"]["run_id"] == run_id
                    assert event["data"]["source"] == "local"
                    assert "diagnosis" in event["data"]
                    break
            assert "runtime_event" in seen
            assert "runtime_analysis_started" in seen
            assert "runtime_analysis" in seen
