"""V10 acceptance uses local simulation / fake sockets only."""
import asyncio
from itertools import count
from datetime import datetime, timezone, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.models.ir import RobotIR
from app.robot.rdk import RdkRobotAdapter
from app.simulator.adapter import SimulatorRobotAdapter
from app.validator import validate_program


_ids = count()


def expr(kind, **fields):
    return {"kind": kind, "block_id": f"expr-{kind}-{next(_ids)}", **fields}


def loop_program(delta=1):
    return {"version": 1, "robot_id": "robot_sim_01", "start_block_id": "start", "program": [
        {"op": "set_variable", "name": "a", "value": expr("number", value=0), "block_id": "init"},
        {"op": "until", "block_id": "until", "condition": expr(
            "compare", operator="GT", left=expr("variable", name="a"), right=expr("number", value=100)),
         "body": [
             {"op": "change_variable", "name": "a", "delta": expr("number", value=delta), "block_id": "inc"},
             {"op": "print", "value": expr("variable", name="a"), "block_id": "print"}]},
        {"op": "stop", "block_id": "stop"}]}


def test_variable_loop_prints_101_and_constant_false_is_rejected():
    program = loop_program()
    assert validate_program(program).valid

    async def scenario():
        sim = SimulatorRobotAdapter("robot_sim_01")
        queue = sim.subscribe()
        await sim.start_program(RobotIR.model_validate(program), "loop-101")
        await asyncio.wait_for(sim._task, 3)
        events = []
        while not queue.empty():
            event = queue.get_nowait()
            if event["type"] == "program_output":
                events.append(event["data"])
        assert [e["text"] for e in events] == [str(i) for i in range(1, 102)]
        assert len({e["seq"] for e in events}) == 101
        assert all(e["run_id"] == "loop-101" for e in events)
        assert sim.program_state == "stopped"
        await sim.close()

    asyncio.run(scenario())
    program["program"][1]["condition"] = expr("boolean", value=False)
    result = validate_program(program)
    assert not result.valid
    assert any(i.code == "infinite_loop" for i in result.issues)


def test_wrong_direction_warns_and_dynamic_sensor_loop_has_runtime_limit():
    result = validate_program(loop_program(-1))
    assert result.valid
    assert any(i.severity == "warning" for i in result.issues)
    program = loop_program()
    program["program"][1]["condition"]["left"] = expr("sensor", name="front_distance")
    assert validate_program(program).valid

    async def scenario():
        sim = SimulatorRobotAdapter("robot_sim_01")
        sim.max_loop_iterations = 5
        await sim.start_program(RobotIR.model_validate(program), "limited")
        await asyncio.wait_for(sim._task, 3)
        assert sim.program_state == "error"
        assert len(sim.outputs) == 5
        assert sim.vx == sim.vy == sim.wz == 0
        await sim.close()
    asyncio.run(scenario())


def test_manual_target_offline_rejection_and_online_sim_isolation():
    with TestClient(app) as client:
        program = loop_program()
        hardware = {**program, "robot_id": "robot_01"}
        assert client.post("/api/program/run", json=hardware).status_code == 409
        assert client.post("/api/program/run", json={
            "target": "RDK", "robot_id": "robot_01", "program": hardware}).status_code == 409
        with client.websocket_connect("/ws/device/robot_01") as device:
            device.send_json({"type": "register", "data": {"robot_id": "robot_01", "device_type": "rdk_x5"}})
            assert device.receive_json()["type"] == "registered"
            rdk = client.app.state.robot_manager.get_robot("robot_01")
            response = client.post("/api/program/run", json={
                "target": "SIM", "robot_id": "robot_sim_01", "program": program})
            assert response.status_code == 200
            assert response.json()["target"] == "SIM"
            assert rdk._current_run_id is None
            assert client.get("/api/robots/robot_01").json()["connection"]["online"]
            assert client.post("/api/program/run", json={
                "target": "SIM", "robot_id": "robot_01", "program": hardware}).status_code == 409


def test_hardware_never_inherits_simulation_and_expired_samples_are_hidden():
    rdk = RdkRobotAdapter("robot_01")
    assert rdk.telemetry()["left_distance"] is None
    rdk.receive_device_event({"type": "telemetry", "data": {
        "robot_id": "robot_01", "source": "simulation", "left_distance": 3.84}})
    assert rdk.telemetry()["left_distance"] is None
    old = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    rdk.receive_device_event({"type": "telemetry", "data": {
        "robot_id": "robot_01", "source": "hardware", "sensor_frame": {
            "source": "hardware", "updated_at": old, "values": {
                "left_distance": {"value": 1.25, "valid": True, "updated_at": old}}}}})
    assert rdk.telemetry()["left_distance"] is None
    assert rdk.telemetry()["sensor_frame"]["values"]["left_distance"]["stale"]


def test_sim_sensor_geometry_led_arm_and_pause():
    async def scenario():
        sim = SimulatorRobotAdapter("robot_sim_01")
        sim.obstacles = [{"x": 1, "y": 0, "width": .2, "height": .4}]
        frame = sim.telemetry()
        assert frame["source"] == "simulation"
        assert .7 < frame["front_distance"] < 1
        assert len(frame["lidar_scan"]) == 36
        assert len(frame["depth_grid"]) > 0
        program = loop_program()
        program["program"] = [
            {"op": "servo", "joint": 2, "angle_deg": 40, "block_id": "arm"},
            {"op": "led_set", "led": 1, "brightness": 75, "block_id": "led"},
            {"op": "move", "direction": "left", "distance_m": .1, "block_id": "move"}]
        await sim.start_program(RobotIR.model_validate(program), "devices")
        await asyncio.sleep(.05)
        await sim.pause(True)
        y = sim.y
        await asyncio.sleep(.12)
        assert sim.y == y
        await sim.pause(False)
        await asyncio.wait_for(sim._task, 3)
        frame = sim.telemetry()
        assert frame["joints"][1] == 40
        assert frame["leds"]["1"] == 75
        assert frame["y"] > .09
        await sim.close()
    asyncio.run(scenario())


def test_reconnect_registers_before_pending_stop_and_requires_matching_ack():
    with TestClient(app) as client:
        registration = {"type": "register", "data": {"robot_id": "robot_01", "device_type": "rdk_x5"}}
        ir = {"version": 1, "robot_id": "robot_01", "start_block_id": "start",
              "program": [{"op": "wait", "seconds": 10, "block_id": "wait"}]}
        with client.websocket_connect("/ws/device/robot_01") as device:
            device.send_json(registration)
            assert device.receive_json()["type"] == "registered"
            run = client.post("/api/program/run", json={"target": "RDK", "robot_id": "robot_01", "program": ir}).json()
            assert device.receive_json()["type"] == "run_program"
        assert client.post("/api/execution/target", json={"target": "SIM"}).status_code == 409
        with client.websocket_connect("/ws/device/robot_01") as device:
            device.send_json(registration)
            assert device.receive_json()["type"] == "registered"
            assert device.receive_json()["type"] == "stop"
            device.send_json({"type": "program_stopped", "data": {"robot_id": "robot_01", "run_id": "old"}})
            assert client.post("/api/execution/target", json={"target": "SIM"}).status_code == 409
            device.send_json({"type": "program_stopped", "data": {"robot_id": "robot_01", "run_id": run["run_id"]}})
            import time
            for _ in range(50):
                if not client.get("/api/robots/robot_01").json()["stop_pending"]:
                    break
                time.sleep(.01)
            assert client.post("/api/execution/target", json={"target": "SIM"}).status_code == 200
