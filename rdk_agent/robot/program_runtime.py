import math
from typing import Any
from datetime import datetime, timezone
import os


def loop_limit():
    return max(1, min(10_000, int(os.getenv("ROBOT_MAX_LOOP_ITERATIONS", "1000"))))


def display_text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
        number = float(value)
        return str(int(number)) if number.is_integer() else str(number)
    return str(value)


def ensure_number(value: Any, block_id: str | None = None) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
        return float(value)
    raise ValueError(f"block {block_id or ''} needs a number")


def ensure_boolean(value: Any, block_id: str | None = None) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError(f"block {block_id or ''} needs a boolean")


def repeat_count(value: int | dict[str, Any], variables: dict[str, Any], sensors: dict[str, Any]) -> int:
    raw = value if isinstance(value, int) and not isinstance(value, bool) else evaluate(value, variables, sensors)
    number = ensure_number(raw)
    if int(number) != number or not 0 <= int(number) <= 100:
        raise ValueError("repeat count must be an integer from 0 to 100")
    return int(number)


def evaluate(expression: dict[str, Any], variables: dict[str, Any], sensors: dict[str, Any], depth: int = 0) -> float | bool | str:
    if depth > 32:
        raise ValueError("expression nesting is too deep")
    kind = expression["kind"]
    if kind in ("number", "boolean", "text"):
        return expression["value"]
    if kind == "variable":
        name = expression["name"]
        if name not in variables:
            raise ValueError(f"variable {name} is not set")
        return variables[name]
    if kind == "sensor":
        name = expression["name"]
        sample = sensors.get("sensor_frame", {}).get("values", {}).get(name)
        if sample:
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(sample["updated_at"])).total_seconds()
                valid = sample.get("valid") and not sample.get("stale") and 0 <= age <= 2
            except (TypeError, ValueError, KeyError):
                valid = False
            if not valid:
                return f"{name}：{'数据过期' if sample.get('stale') else '未接入/无效'}"
            return sample["value"]
        value = sensors.get(name)
        if value is None:
            return f"{name}：未接入/无效"
        return value
    if kind == "text_join":
        return "".join(display_text(evaluate(item, variables, sensors, depth + 1)) for item in expression["items"])
    if kind == "arithmetic":
        left = ensure_number(evaluate(expression["left"], variables, sensors, depth + 1), expression["left"]["block_id"])
        right = ensure_number(evaluate(expression["right"], variables, sensors, depth + 1), expression["right"]["block_id"])
        operator = expression["operator"]
        if operator == "ADD":
            result = left + right
        elif operator == "MINUS":
            result = left - right
        elif operator == "MULTIPLY":
            result = left * right
        elif operator == "DIVIDE":
            if right == 0:
                raise ValueError("division by zero")
            result = left / right
        elif operator == "POWER":
            result = left ** right
        else:
            raise ValueError("unsupported arithmetic expression")
        if not math.isfinite(result):
            raise ValueError("arithmetic result must be finite")
        return result
    if kind == "not":
        return not ensure_boolean(evaluate(expression["operand"], variables, sensors, depth + 1), expression["operand"]["block_id"])
    if kind in ("logic", "compare"):
        left = evaluate(expression["left"], variables, sensors, depth + 1)
        right = evaluate(expression["right"], variables, sensors, depth + 1)
        operator = expression["operator"]
        if kind == "logic":
            if operator == "AND":
                return ensure_boolean(left, expression["left"]["block_id"]) and ensure_boolean(right, expression["right"]["block_id"])
            if operator == "OR":
                return ensure_boolean(left, expression["left"]["block_id"]) or ensure_boolean(right, expression["right"]["block_id"])
        if operator in ("EQ", "NEQ"):
            return left == right if operator == "EQ" else left != right
        left_number = ensure_number(left, expression["left"]["block_id"])
        right_number = ensure_number(right, expression["right"]["block_id"])
        comparisons = {
            "LT": left_number < right_number,
            "LTE": left_number <= right_number,
            "GT": left_number > right_number,
            "GTE": left_number >= right_number,
        }
        if operator in comparisons:
            return comparisons[operator]
    raise ValueError("unsupported expression")
