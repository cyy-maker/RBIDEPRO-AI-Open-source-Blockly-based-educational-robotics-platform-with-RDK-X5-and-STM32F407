import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "rdk_agent"))

from protocol import ProtocolError, validate_program  # noqa: E402


def program(*instructions):
    return {
        "version": 1,
        "robot_id": "robot_01",
        "start_block_id": "start",
        "program": [{"block_id": f"block-{index}", **instruction} for index, instruction in enumerate(instructions)],
    }


def number(value, block_id="number"):
    return {"kind": "number", "value": float(value), "block_id": block_id}


def text(value, block_id="text"):
    return {"kind": "text", "value": value, "block_id": block_id}


def variable(name, block_id="variable"):
    return {"kind": "variable", "name": name, "block_id": block_id}


def test_rdk_agent_protocol_accepts_legal_robot_ir():
    result = validate_program(program(
        {"op": "set_speed", "value": 0.3},
        {"op": "move", "direction": "forward", "distance_m": 1.0},
        {"op": "rotate", "angle_deg": 90.0},
        {"op": "stop"},
    ), "robot_01")
    assert [command["op"] for command in result["program"]] == ["set_speed", "move", "rotate", "stop"]


def test_rdk_agent_protocol_rejects_illegal_op_and_non_finite():
    with pytest.raises(ProtocolError):
        validate_program(program({"op": "python", "code": "print(1)"}), "robot_01")
    with pytest.raises(ProtocolError):
        validate_program(program({"op": "set_speed", "value": float("inf")}), "robot_01")


def test_rdk_agent_protocol_accepts_v07_variable_text_and_control_ir():
    result = validate_program(program(
        {"op": "set_variable", "name": "x", "value": number(10, "x-value")},
        {"op": "change_variable", "name": "x", "delta": number(5, "delta")},
        {"op": "print", "value": variable("x", "x-print")},
        {"op": "repeat", "count": number(3, "count"),
         "body": [{"op": "print", "value": text("A", "a-text"), "block_id": "repeat-print"}]},
    ), "robot_01")
    assert [command["op"] for command in result["program"]] == ["set_variable", "change_variable", "print", "repeat"]


def test_rdk_agent_protocol_rejects_invalid_v07_expression_shapes():
    with pytest.raises(ProtocolError):
        validate_program(program({"op": "set_variable", "name": "\x00", "value": number(1)}), "robot_01")
    with pytest.raises(ProtocolError):
        validate_program(program({"op": "print", "value": {"kind": "python", "value": "x", "block_id": "bad"}}), "robot_01")
