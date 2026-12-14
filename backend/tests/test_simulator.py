import asyncio
import math

import pytest

from app.models.ir import RobotIR
from app.simulator.adapter import SimulatorRobotAdapter


def program(*instructions):
    return RobotIR.model_validate({
        "version": 1, "robot_id": "robot_01", "start_block_id": "start",
        "program": [{"block_id": f"block-{index}", **instruction} for index, instruction in enumerate(instructions)],
    })


def num(value, block_id="number"):
    return {"kind": "number", "value": float(value), "block_id": block_id}


def txt(value, block_id="text"):
    return {"kind": "text", "value": value, "block_id": block_id}


def var(name, block_id="variable"):
    return {"kind": "variable", "name": name, "block_id": block_id}


def add(left, right, block_id="add"):
    return {"kind": "arithmetic", "operator": "ADD", "left": left, "right": right, "block_id": block_id}


def gt(left, right, block_id="gt"):
    return {"kind": "compare", "operator": "GT", "left": left, "right": right, "block_id": block_id}


def join(items, block_id="join"):
    return {"kind": "text_join", "items": items, "block_id": block_id}


async def run_outputs(*instructions):
    robot = SimulatorRobotAdapter()
    try:
        await robot.start(program(*instructions))
        await asyncio.wait_for(robot._task, timeout=2)
        return robot.summary()["outputs"]
    finally:
        await robot.close()


def test_forward_turn_and_lateral_move():
    async def scenario():
        robot = SimulatorRobotAdapter()
        try:
            await robot.start(program(
                {"op": "set_speed", "value": 1.0},
                {"op": "move", "direction": "forward", "distance_m": 0.1},
            {"op": "rotate", "angle_deg": 9},
                {"op": "move", "direction": "left", "distance_m": 0.1},
                {"op": "stop"},
            ))
            await asyncio.wait_for(robot._task, timeout=2)
            state = robot.telemetry()
            assert state["x"] == pytest.approx(0.1 - math.sin(math.radians(9)) * 0.1, abs=0.001)
            assert state["y"] == pytest.approx(math.cos(math.radians(9)) * 0.1, abs=0.001)
            assert state["yaw"] == pytest.approx(9)
            assert state["vx"] == state["vy"] == state["wz"] == 0
            assert state["program_state"] == "stopped"
            assert robot.summary()["distance_m"] == pytest.approx(0.2, abs=0.001)
        finally:
            await robot.close()
    asyncio.run(scenario())


def test_v07_variables_text_print_and_control_execution():
    async def scenario():
        assert await run_outputs(
            {"op": "set_variable", "name": "x", "value": num(10, "x-value")},
            {"op": "print", "value": var("x", "x-print")},
        ) == ["10"]

        assert await run_outputs(
            {"op": "set_variable", "name": "x", "value": num(10, "x-initial")},
            {"op": "set_variable", "name": "x", "value": add(var("x", "x-ref"), num(5, "five"), "plus")},
            {"op": "print", "value": var("x", "x-print-2")},
        ) == ["15"]

        assert await run_outputs(
            {"op": "set_variable", "name": "name", "value": txt("华小光", "name-value")},
            {"op": "print", "value": join([txt("你好，", "hello"), var("name", "name-ref")], "greeting")},
        ) == ["你好，华小光"]

        assert await run_outputs(
            {"op": "set_variable", "name": "x", "value": num(10, "if-x")},
            {"op": "if", "condition": gt(var("x", "if-x-ref"), num(5, "if-five"), "if-gt"),
             "then_body": [{"op": "print", "value": txt("OK", "ok-text"), "block_id": "then-print"}],
             "else_body": []},
        ) == ["OK"]

        assert await run_outputs(
            {"op": "repeat", "count": 3,
             "body": [{"op": "print", "value": txt("A", "a-text"), "block_id": "repeat-print"}]},
        ) == ["A", "A", "A"]

    asyncio.run(scenario())


def test_stop_interrupts_wait_and_zeros_velocity():
    async def scenario():
        robot = SimulatorRobotAdapter()
        queue = robot.subscribe()
        try:
            await robot.start(program(
                {"op": "set_velocity", "axis": "x", "value": 0.5},
                {"op": "wait", "seconds": 5}, {"op": "stop"},
            ))
            await asyncio.sleep(0.03)
            await asyncio.wait_for(robot.stop(), timeout=0.3)
            stopped_x = robot.x
            await asyncio.sleep(0.12)
            assert robot.x == stopped_x
            assert robot.vx == robot.vy == robot.wz == 0
            assert robot.program_state == "stopped"
            events = []
            while not queue.empty():
                events.append(queue.get_nowait()["type"])
            assert "program_stopped" in events
            assert "program_finished" not in events
        finally:
            await robot.close()
    asyncio.run(scenario())


def test_collision_stops_and_reports_force_and_block():
    async def scenario():
        robot = SimulatorRobotAdapter()
        robot.obstacles = [{"x": 0.25, "y": -0.3, "width": 0.2, "height": 0.6}]
        queue = robot.subscribe()
        try:
            initial_distance = robot.telemetry()["front_distance"]
            assert initial_distance == pytest.approx(0.09)
            await robot.start(program({"op": "set_speed", "value": 1},
                                      {"op": "move", "direction": "forward", "distance_m": 0.4}))
            await asyncio.wait_for(robot._task, timeout=2)
            assert robot.x <= 0.09
            assert robot.program_state == "error"
            assert robot.vx == robot.vy == robot.wz == 0
            assert robot.left_force > 0 and robot.right_force > 0
            assert robot.summary()["collision_count"] == 1
            collisions = []
            while not queue.empty():
                event = queue.get_nowait()
                if event["type"] == "collision":
                    collisions.append(event)
            assert len(collisions) == 1
            assert collisions[0]["data"]["block_id"] == "block-1"
        finally:
            await robot.close()
    asyncio.run(scenario())


def test_navigation_avoids_obstacle():
    async def scenario():
        robot = SimulatorRobotAdapter()
        robot.obstacles = [{"x": 0.25, "y": -0.2, "width": 0.2, "height": 0.4}]
        try:
            await robot.start(program(
                {"op": "set_speed", "value": 1}, {"op": "avoidance", "enabled": True},
                {"op": "goto", "x": 0.8, "y": 0},
            ))
            await asyncio.wait_for(robot._task, timeout=4)
            assert robot.x == pytest.approx(0.8, abs=0.001)
            assert robot.y == pytest.approx(0, abs=0.001)
            assert robot.summary()["collision_count"] == 0
            assert robot.summary()["avoidance_events"] == 1
            assert len(robot.path) >= 3
            assert all(robot._free(point["x"], point["y"]) for point in robot.trail)
        finally:
            await robot.close()
    asyncio.run(scenario())


def test_until_guard_and_expression_whitelist():
    async def scenario():
        robot = SimulatorRobotAdapter()
        try:
            await robot.start(program({
                "op": "until", "condition": {"kind": "boolean", "value": False, "block_id": "condition"},
                "body": [{"op": "stop", "block_id": "body"}],
            }))
            await asyncio.wait_for(robot._task, timeout=2)
            assert robot.program_state == "error"
            assert "1000" in robot.summary()["history_tail"][-1]["message"]
            with pytest.raises(ValueError):
                robot._evaluate({"kind": "python", "value": "not executable"})
        finally:
            await robot.close()
    asyncio.run(scenario())
