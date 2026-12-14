import math
from ipaddress import IPv4Address
from typing import Any


ALLOWED_OPS = {
    "set_variable", "change_variable", "print", "screen_write", "screen_clear",
    "led_set", "led_breathe", "led_breathe_stop", "udp_send", "udp_receive",
    "set_speed", "move", "rotate", "stop", "wait", "goto", "servo", "servo_reset",
    "repeat", "until", "if",
}
MOVES = {"forward", "backward", "left", "right"}
EXPR_KINDS = {
    "number", "boolean", "text", "variable", "sensor", "arithmetic",
    "compare", "logic", "not", "text_join",
}
SENSORS = {
    "front_distance", "left_distance", "right_distance", "rear_distance",
    "left_force", "right_force", "rear_force", "x", "y", "yaw",
    "lidar_distance", "depth_distance", "contact_force",
}


class ProtocolError(ValueError):
    pass


def finite(value: Any, field: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
        raise ProtocolError(f"{field} must be a finite number")
    return float(value)


def valid_variable_name(name: Any) -> bool:
    return isinstance(name, str) and 0 < len(name) <= 64 and not any(ord(ch) < 32 or ord(ch) == 127 for ch in name)


def validate_expression(expression: Any) -> None:
    if not isinstance(expression, dict):
        raise ProtocolError("expression must be an object")
    if not isinstance(expression.get("block_id"), str) or not expression["block_id"]:
        raise ProtocolError("expression missing block_id")
    kind = expression.get("kind")
    if kind not in EXPR_KINDS:
        raise ProtocolError("unsupported expression")
    if kind == "number":
        finite(expression.get("value"), "number")
    elif kind == "boolean":
        if not isinstance(expression.get("value"), bool):
            raise ProtocolError("boolean expression value is invalid")
    elif kind == "text":
        if not isinstance(expression.get("value"), str) or len(expression["value"]) > 2000:
            raise ProtocolError("text expression value is invalid")
    elif kind == "variable":
        if not valid_variable_name(expression.get("name")):
            raise ProtocolError("variable name is invalid")
    elif kind == "sensor":
        if expression.get("name") not in SENSORS:
            raise ProtocolError("sensor name is invalid")
    elif kind == "arithmetic":
        if expression.get("operator") not in {"ADD", "MINUS", "MULTIPLY", "DIVIDE", "POWER"}:
            raise ProtocolError("arithmetic operator is invalid")
        validate_expression(expression.get("left"))
        validate_expression(expression.get("right"))
    elif kind == "compare":
        if expression.get("operator") not in {"EQ", "NEQ", "LT", "LTE", "GT", "GTE"}:
            raise ProtocolError("compare operator is invalid")
        validate_expression(expression.get("left"))
        validate_expression(expression.get("right"))
    elif kind == "logic":
        if expression.get("operator") not in {"AND", "OR"}:
            raise ProtocolError("logic operator is invalid")
        validate_expression(expression.get("left"))
        validate_expression(expression.get("right"))
    elif kind == "not":
        validate_expression(expression.get("operand"))
    elif kind == "text_join":
        items = expression.get("items")
        if not isinstance(items, list) or len(items) > 64:
            raise ProtocolError("text_join items are invalid")
        for item in items:
            validate_expression(item)


def validate_body(body: Any) -> None:
    if not isinstance(body, list):
        raise ProtocolError("body must be a list")
    for child in body:
        validate_command(child)


def validate_program(message: dict[str, Any], robot_id: str) -> dict[str, Any]:
    if not isinstance(message, dict):
        raise ProtocolError("program must be a JSON object")
    if message.get("version") != 1 or message.get("robot_id") != robot_id:
        raise ProtocolError("program version or robot_id is invalid")
    if not isinstance(message.get("start_block_id"), str):
        raise ProtocolError("program missing start_block_id")
    program = message.get("program")
    if not isinstance(program, list) or not program:
        raise ProtocolError("program is empty")
    for command in program:
        validate_command(command)
    return message


def validate_command(command: Any) -> None:
    if not isinstance(command, dict):
        raise ProtocolError("command must be an object")
    if not isinstance(command.get("block_id"), str) or not command["block_id"]:
        raise ProtocolError("command missing block_id")
    op = command.get("op")
    if op not in ALLOWED_OPS:
        raise ProtocolError("unsupported operation")
    if op == "set_speed":
        value = finite(command.get("value"), "speed")
        if not 0.01 <= value <= 1:
            raise ProtocolError("speed is out of range")
    elif op == "move":
        if command.get("direction") not in MOVES:
            raise ProtocolError("move direction is invalid")
        distance = finite(command.get("distance_m"), "distance")
        if not 0 <= distance <= 10:
            raise ProtocolError("distance is out of range")
    elif op == "rotate":
        angle = finite(command.get("angle_deg"), "angle")
        if not -360 <= angle <= 360:
            raise ProtocolError("angle is out of range")
    elif op == "wait":
        seconds = finite(command.get("seconds"), "wait seconds")
        if not 0 <= seconds <= 60:
            raise ProtocolError("wait time is out of range")
    elif op == "goto":
        x = finite(command.get("x"), "x")
        y = finite(command.get("y"), "y")
        if not (-4 <= x <= 4 and -4 <= y <= 4):
            raise ProtocolError("coordinates are out of range")
    elif op == "servo":
        if command.get("joint") not in (1, 2, 3):
            raise ProtocolError("servo joint is invalid")
        angle = finite(command.get("angle_deg"), "servo angle")
        if not 0 <= angle <= 180:
            raise ProtocolError("servo angle is out of range")
    elif op == "set_variable":
        if not valid_variable_name(command.get("name")):
            raise ProtocolError("variable name is invalid")
        validate_expression(command.get("value"))
    elif op == "change_variable":
        if not valid_variable_name(command.get("name")):
            raise ProtocolError("variable name is invalid")
        validate_expression(command.get("delta"))
    elif op == "print":
        validate_expression(command.get("value"))
    elif op == "screen_write":
        validate_expression(command.get("value"))
    elif op == "screen_clear":
        pass
    elif op == "led_set":
        if command.get("led") not in (1, 2, 3):
            raise ProtocolError("LED index must be 1, 2 or 3")
        brightness = finite(command.get("brightness"), "brightness")
        if not 0 <= brightness <= 100:
            raise ProtocolError("LED brightness must be from 0 to 100")
    elif op == "led_breathe":
        if command.get("led") not in (1, 2, 3):
            raise ProtocolError("LED index must be 1, 2 or 3")
        period = finite(command.get("period_s"), "period_s")
        if not 0.2 <= period <= 20:
            raise ProtocolError("LED breathe period must be from 0.2 to 20 seconds")
    elif op == "led_breathe_stop":
        if command.get("led") not in (1, 2, 3):
            raise ProtocolError("LED index must be 1, 2 or 3")
    elif op == "udp_send":
        try:
            IPv4Address(command.get("target_ip"))
        except Exception as exc:
            raise ProtocolError("invalid UDP target IPv4 address") from exc

        port = command.get("port")
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            raise ProtocolError("UDP port must be from 1 to 65535")

        validate_expression(command.get("message"))
    elif op == "udp_receive":
        try:
            IPv4Address(command.get("source_ip"))
        except Exception as exc:
            raise ProtocolError("invalid UDP source IPv4 address") from exc

        port = command.get("port")
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            raise ProtocolError("UDP port must be from 1 to 65535")

        timeout_s = finite(command.get("timeout_s"), "UDP timeout")
        if not 0.1 <= timeout_s <= 30:
            raise ProtocolError("UDP timeout must be from 0.1 to 30 seconds")

        if not valid_variable_name(command.get("variable")):
            raise ProtocolError("UDP receive variable is invalid")
    elif op == "repeat":
        count = command.get("count")
        if isinstance(count, int) and not isinstance(count, bool):
            if not 0 <= count <= 100:
                raise ProtocolError("repeat count is out of range")
        else:
            validate_expression(count)
        validate_body(command.get("body"))
    elif op == "until":
        validate_expression(command.get("condition"))
        validate_body(command.get("body"))
    elif op == "if":
        validate_expression(command.get("condition"))
        validate_body(command.get("then_body"))
        validate_body(command.get("else_body"))
