import time

from fastapi.testclient import TestClient

from app.main import app


def robot_ir(*instructions, robot_id="robot_sim_01"):
    return {
        "version": 1,
        "robot_id": robot_id,
        "start_block_id": "start",
        "program": [{"block_id": f"block-{index}", **instruction} for index, instruction in enumerate(instructions)],
    }


def number(value, block_id="number"):
    return {"kind": "number", "value": float(value), "block_id": block_id}


def text(value, block_id="text"):
    return {"kind": "text", "value": value, "block_id": block_id}


def variable(name, block_id="variable"):
    return {"kind": "variable", "name": name, "block_id": block_id}


def arithmetic(operator, left, right, block_id="arithmetic"):
    return {"kind": "arithmetic", "operator": operator, "left": left, "right": right, "block_id": block_id}


def test_health_and_robot_listing():
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        robots = client.get("/api/robots").json()
        ids = {robot["robot_id"] for robot in robots}
        assert {"robot_01", "robot_sim_01"} <= ids


def test_validate_accepts_v03_robot_ir_and_rejects_bad_inputs():
    with TestClient(app) as client:
        valid = client.post("/api/program/validate", json=robot_ir(
            {"op": "set_speed", "value": 0.5},
            {"op": "move", "direction": "forward", "distance_m": 0.2},
            {"op": "rotate", "angle_deg": 90.0},
            {"op": "goto", "x": 0.1, "y": 0.1},
            {"op": "servo", "joint": 1, "angle_deg": 90.0},
            {"op": "servo_reset"},
            {"op": "stop"},
        )).json()
        assert valid["valid"] is True

        illegal_op = client.post("/api/program/validate", json=robot_ir({"op": "python", "code": "print(1)"})).json()
        assert illegal_op["valid"] is False
        assert illegal_op["issues"][0]["code"] == "unsupported_op"

        illegal_speed = client.post("/api/program/validate", json=robot_ir({"op": "set_speed", "value": 2.0})).json()
        assert illegal_speed["valid"] is False


def test_blockly_starter_regression_uses_current_ops_and_runs():
    generated = {
        "version": 1,
        "robot_id": "robot_sim_01",
        "start_block_id": "starter_start",
        "program": [
            {"block_id": "starter_speed", "op": "set_speed", "value": 0.3},
            {"block_id": "starter_forward", "op": "move", "direction": "forward", "distance_m": 1.0},
            {"block_id": "starter_turn", "op": "rotate", "angle_deg": 90.0},
            {"block_id": "starter_stop", "op": "stop"},
        ],
    }
    ops = [command["op"] for command in generated["program"]]
    assert "start" not in ops
    assert "program_start" not in ops
    assert ops == ["set_speed", "move", "rotate", "stop"]

    with TestClient(app) as client:
        validation = client.post("/api/program/validate", json=generated)
        assert validation.status_code == 200
        assert validation.json()["valid"] is True
        response = client.post("/api/program/run", json=generated)
        assert response.status_code == 200
        assert response.json()["accepted"] is True
        client.post("/api/program/stop", json={"robot_id": "robot_sim_01"})


def test_run_conflict_stop_and_websocket_telemetry():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/robots/robot_sim_01", headers={"origin": "http://127.0.0.1:5173"}) as ws:
            first = ws.receive_json()
            assert first["type"] == "telemetry"
            assert first["data"]["robot_id"] == "robot_sim_01"

            program = robot_ir(
                {"op": "set_speed", "value": 0.2},
                {"op": "move", "direction": "forward", "distance_m": 0.3},
                {"op": "wait", "seconds": 0.2},
                {"op": "stop"},
            )
            started = client.post("/api/program/run", json=program)
            assert started.status_code == 200
            assert started.json()["accepted"] is True
            assert client.post("/api/program/run", json=program).status_code == 409

            seen = []
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline and "program_started" not in seen:
                seen.append(ws.receive_json()["type"])
            assert "program_started" in seen

            stopped = client.post("/api/program/stop", json={"robot_id": "robot_sim_01"})
            assert stopped.status_code == 200
            assert stopped.json()["stopped"] is True

            messages = []
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline and "program_stopped" not in messages:
                event = ws.receive_json()
                messages.append(event["type"])
                if event["type"] == "telemetry":
                    assert "x" in event["data"]
                    assert "current_block_id" in event["data"]
            assert "program_stopped" in messages


def test_http_run_body_wrapper_is_supported():
    with TestClient(app) as client:
        program = robot_ir({"op": "set_speed", "value": 1.0}, {"op": "stop"})
        response = client.post("/api/program/run", json={"robot_id": "robot_sim_01", "program": program})
        assert response.status_code == 200
        assert response.json()["robot_id"] == "robot_sim_01"


def test_v07_print_returns_over_existing_websocket():
    with TestClient(app) as client:
        with client.websocket_connect("/ws/robots/robot_sim_01", headers={"origin": "http://127.0.0.1:5173"}) as ws:
            assert ws.receive_json()["type"] == "telemetry"
            program = robot_ir(
                {"op": "set_variable", "name": "x", "value": number(10, "x-initial")},
                {"op": "set_variable", "name": "x", "value": arithmetic("ADD", variable("x", "x-ref"), number(5, "five"), "plus")},
                {"op": "print", "value": variable("x", "x-print")},
            )
            response = client.post("/api/program/run", json=program)
            assert response.status_code == 200
            outputs = []
            events = []
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline and "program_finished" not in events:
                event = ws.receive_json()
                events.append(event["type"])
                if event["type"] == "program_output":
                    outputs.append(event["data"]["text"])
            assert outputs == ["15"]
            assert "program_finished" in events


def test_v07_backend_validation_rejects_expression_errors():
    with TestClient(app) as client:
        undefined = client.post("/api/program/validate", json=robot_ir(
            {"op": "print", "value": variable("missing", "missing-var")}
        )).json()
        assert undefined["valid"] is False
        assert any(issue["code"] == "undefined_variable" for issue in undefined["issues"])

        divide_by_zero = client.post("/api/program/validate", json=robot_ir(
            {"op": "print", "value": arithmetic("DIVIDE", number(1, "one"), number(0, "zero"), "divide")}
        )).json()
        assert divide_by_zero["valid"] is False
        assert any(issue["code"] == "division_by_zero" for issue in divide_by_zero["issues"])
