import time

from fastapi.testclient import TestClient

from app.main import app


def robot_ir(*instructions):
    program = {
        "version": 1,
        "robot_id": "robot_01",
        "start_block_id": "start",
        "program": [{"block_id": f"block-{index}", **instruction} for index, instruction in enumerate(instructions)],
    }
    return {"target": "RDK", "robot_id": "robot_01", "program": program}


def register(device):
    device.send_json({"type": "register", "data": {"robot_id": "robot_01", "device_type": "rdk_x5", "agent_version": "test"}})
    assert device.receive_json()["type"] == "registered"


def test_rdk_register_heartbeat_online_and_offline():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/device/robot_01") as device:
            register(device)
            status = client.get("/api/robots/robot_01").json()
            assert status["program_state"] == "online"
            assert status["device_type"] == "rdk_x5"
            assert status["agent_version"] == "test"

            device.send_json({"type": "heartbeat", "data": {"robot_id": "robot_01", "timestamp": time.time()}})
            assert client.get("/api/robots/robot_01").json()["last_seen"]

        assert client.get("/api/robots/robot_01").json()["program_state"] == "offline"


def test_rdk_adapter_run_stop_and_run_id():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/device/robot_01") as device:
            register(device)
            response = client.post("/api/program/run", json=robot_ir(
                {"op": "set_speed", "value": 0.3},
                {"op": "move", "direction": "forward", "distance_m": 5.0},
                {"op": "stop"},
            ))
            assert response.status_code == 200
            run_id = response.json()["run_id"]

            command = device.receive_json()
            assert command["type"] == "run_program"
            assert command["data"]["robot_id"] == "robot_01"
            assert command["data"]["run_id"] == run_id
            assert command["data"]["program"]["program"][1]["op"] == "move"

            duplicate = client.post("/api/program/run", json=robot_ir({"op": "stop"}))
            assert duplicate.status_code == 409

            stopped = client.post("/api/program/stop", json={"robot_id": "robot_01"})
            assert stopped.status_code == 200
            stop = device.receive_json()
            assert stop["type"] == "stop"
            assert stop["data"]["run_id"] == run_id


def test_rdk_illegal_op_rejected_before_device_command():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/device/robot_01") as device:
            register(device)
            response = client.post("/api/program/run", json=robot_ir({"op": "python", "code": "print(1)"}))
            assert response.status_code == 422
            assert response.json()["detail"]["issues"][0]["code"] == "unsupported_op"


def test_rdk_device_events_and_telemetry_reach_robot_websocket():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/robots/robot_01", headers={"origin": "http://127.0.0.1:5173"}) as robot_ws:
            assert robot_ws.receive_json()["type"] == "telemetry"
            with client.websocket_connect("/ws/device/robot_01") as device:
                register(device)
                response = client.post("/api/program/run", json=robot_ir({"op": "wait", "seconds": 0.1}, {"op": "stop"}))
                run_id = response.json()["run_id"]
                assert device.receive_json()["type"] == "run_program"

                device.send_json({"type": "program_started", "data": {"robot_id": "robot_01", "run_id": run_id, "current_block_id": "block-0"}})
                device.send_json({"type": "telemetry", "data": {
                    "robot_id": "robot_01", "run_id": run_id, "timestamp": time.time(),
                    "x": 0.2, "y": 0.0, "yaw": 0.0, "vx": 0.1, "vy": 0.0, "wz": 0.0,
                    "front_distance": None, "left_distance": None, "right_distance": None, "rear_distance": None,
                    "left_force": 0.0, "right_force": 0.0, "rear_force": 0.0, "battery": None,
                    "program_state": "running", "current_block_id": "block-0",
                }})
                device.send_json({"type": "program_finished", "data": {"robot_id": "robot_01", "run_id": run_id, "current_block_id": "block-1"}})

                seen = []
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline and "program_finished" not in seen:
                    event = robot_ws.receive_json()
                    seen.append(event["type"])
                    if event["type"] == "telemetry" and event["data"].get("run_id") == run_id:
                        assert event["data"]["robot_id"] == "robot_01"
                        assert event["data"]["front_distance"] is None
                assert "program_started" in seen
                assert "program_finished" in seen


def test_rdk_disconnect_marks_offline_and_stops_run():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/device/robot_01") as device:
            register(device)
            response = client.post("/api/program/run", json=robot_ir({"op": "wait", "seconds": 5.0}, {"op": "stop"}))
            assert response.status_code == 200
            assert device.receive_json()["type"] == "run_program"
        status = client.get("/api/robots/robot_01").json()
        assert status["program_state"] == "offline"
        assert status["vx"] == 0
        assert status["vy"] == 0
        assert status["wz"] == 0
