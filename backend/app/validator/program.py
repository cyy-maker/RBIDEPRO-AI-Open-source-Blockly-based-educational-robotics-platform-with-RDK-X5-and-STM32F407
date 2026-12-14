"""确定性的安全检查。AI 无权改变检查结果或执行权限。"""

import math
from typing import Any
from ipaddress import IPv4Address

from pydantic import ValidationError

from app.models.ir import Issue, OPS, RobotIR, ValidationResult

MAX_NODES = 512
MAX_DEPTH = 12
MAX_STEPS = 10_000
_UNKNOWN = object()


def _writes(body):
    names = set()
    for node in body:
        if node["op"] in ("set_variable", "change_variable"):
            names.add(node["name"])
        if node["op"] == "udp_receive":
            names.add(node["variable"])
        for key in ("body", "then_body", "else_body"):
            names.update(_writes(node.get(key, [])))
    return names


def _loop_env(body, env):
    # A value known before entry is not constant across loop iterations.
    changed = _writes(body)
    return {name: ({**value, "value": _UNKNOWN} if name in changed else value)
            for name, value in env.items()}


def _valid_variable_name(name: Any) -> bool:
    return isinstance(name, str) and 0 < len(name) <= 64 and not any(ord(ch) < 32 or ord(ch) == 127 for ch in name)


def _block_at(raw: Any, location: tuple) -> str | None:
    block_id = raw.get("start_block_id") if isinstance(raw, dict) else None
    current = raw
    for part in location:
        if isinstance(current, dict):
            block_id = current.get("block_id", block_id)
            if part in current:
                current = current[part]
        elif isinstance(current, list) and isinstance(part, int) and part < len(current):
            current = current[part]
    if isinstance(current, dict):
        block_id = current.get("block_id", block_id)
    return block_id if isinstance(block_id, str) else None


def _constant(expr: dict, env: dict[str, dict[str, Any]] | None = None):
    kind = expr["kind"]
    if kind in ("number", "boolean", "text"):
        return expr["value"]
    if kind == "variable":
        if env is None:
            return _UNKNOWN
        info = env.get(expr["name"])
        return _UNKNOWN if info is None else info.get("value", _UNKNOWN)
    if kind == "sensor":
        return _UNKNOWN
    if kind == "text_join":
        values = [_constant(item, env) for item in expr["items"]]
        if any(value is _UNKNOWN for value in values):
            return _UNKNOWN
        return "".join(_display_text(value) for value in values)
    if kind == "arithmetic":
        left, right = _constant(expr["left"], env), _constant(expr["right"], env)
        if left is _UNKNOWN or right is _UNKNOWN:
            return _UNKNOWN
        if not _is_number(left) or not _is_number(right):
            return _UNKNOWN
        try:
            result = {
                "ADD": lambda: float(left) + float(right),
                "MINUS": lambda: float(left) - float(right),
                "MULTIPLY": lambda: float(left) * float(right),
                "DIVIDE": lambda: _UNKNOWN if float(right) == 0 else float(left) / float(right),
                "POWER": lambda: float(left) ** float(right),
            }[expr["operator"]]()
        except (OverflowError, ValueError):
            return _UNKNOWN
        return result if result is _UNKNOWN or _is_number(result) else _UNKNOWN
    if kind == "not":
        operand = _constant(expr["operand"], env)
        return _UNKNOWN if operand is _UNKNOWN else not operand
    left, right = _constant(expr["left"], env), _constant(expr["right"], env)
    if left is _UNKNOWN or right is _UNKNOWN:
        return _UNKNOWN
    operator = expr["operator"]
    if kind == "logic":
        return bool(left and right) if operator == "AND" else bool(left or right)
    return {
        "EQ": lambda: left == right, "NEQ": lambda: left != right,
        "LT": lambda: left < right, "LTE": lambda: left <= right,
        "GT": lambda: left > right, "GTE": lambda: left >= right,
    }[operator]()


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _display_text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if _is_number(value):
        number = float(value)
        return str(int(number)) if number.is_integer() else str(number)
    return str(value)


def validate_program(raw: Any) -> ValidationResult:
    issues: list[Issue] = []

    def add(code: str, message: str, block_id=None, severity="error"):
        if len(issues) < 100:
            issues.append(Issue(severity=severity, block_id=block_id if isinstance(block_id, str) else None,
                                code=code, message=message))

    # 在 Pydantic 递归解析前限制结构大小，避免恶意或误操作造成栈/资源耗尽。
    stack = [(raw, 0, None)]
    nodes = 0
    while stack:
        item, depth, owner = stack.pop()
        nodes += 1
        if nodes > MAX_NODES * 12 or depth > MAX_DEPTH * 3:
            add("complexity", "程序结构过大或嵌套过深，请拆成更小的程序。", owner)
            return ValidationResult(valid=False, issues=issues)
        if isinstance(item, dict):
            owner = item.get("block_id", owner)
            if "op" in item and (not isinstance(item["op"], str) or item["op"] not in OPS):
                add("unsupported_op", "程序包含不支持的操作。", owner)
            stack.extend((v, depth + 1, owner) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1, owner) for v in item)
        elif isinstance(item, float) and not math.isfinite(item):
            add("non_finite", "数值不能为 NaN 或 Infinity。", owner)
    if issues:
        return ValidationResult(valid=False, issues=issues)

    try:
        ir = RobotIR.model_validate(raw)
    except (ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            for error in exc.errors(include_url=False, include_input=False):
                field = str(error["loc"][-1]) if error["loc"] else "程序"
                labels = {"value": "速度或数值", "distance_m": "距离（0～10 米）",
                          "angle_deg": "角度", "seconds": "等待时间（0～60 秒）",
                          "count": "重复次数（0～100 整数）", "start_block_id": "开始积木",
                          "block_id": "积木标识", "x": "X 坐标（-4～4 米）", "y": "Y 坐标（-4～4 米）"}
                label = labels.get(field, field)
                missing = error["type"] == "missing"
                add("missing_parameter" if missing else "invalid_parameter",
                    f"缺少参数：{label}。" if missing else f"参数不合法：{label}。请检查类型和允许范围。",
                    _block_at(raw, error["loc"]))
        else:
            add("invalid_ir", "程序格式不合法。")
        return ValidationResult(valid=False, issues=issues)

    data = ir.model_dump()
    if not ir.start_block_id:
        add("missing_start", "请先添加“当程序开始”积木。")
    if not ir.program:
        add("empty_program", "程序为空，请连接至少一条指令。", ir.start_block_id)

    block_ids: set[str] = set()
    instruction_count = 0

    def check_id(node: dict):
        bid = node["block_id"]
        if bid in block_ids:
            add("duplicate_block_id", "积木标识重复，请重新生成程序。", bid)
        block_ids.add(bid)

    def info(value_type: str, value: Any = _UNKNOWN) -> dict[str, Any]:
        return {"type": value_type, "value": value}

    def merge_env(left: dict[str, dict[str, Any]], right: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for name in left.keys() & right.keys():
            left_info, right_info = left[name], right[name]
            value_type = left_info["type"] if left_info["type"] == right_info["type"] else "unknown"
            left_value, right_value = left_info.get("value", _UNKNOWN), right_info.get("value", _UNKNOWN)
            value = left_value if left_value is not _UNKNOWN and left_value == right_value else _UNKNOWN
            merged[name] = info(value_type, value)
        return merged

    def expression_info(expr: dict, env: dict[str, dict[str, Any]]) -> dict[str, Any]:
        check_id(expr)
        kind = expr["kind"]
        if kind == "number":
            return info("number", expr["value"])
        if kind == "boolean":
            return info("boolean", expr["value"])
        if kind == "text":
            return info("string", expr["value"])
        if kind == "sensor":
            return info("number")
        if kind == "variable":
            name = expr["name"]
            if not _valid_variable_name(name):
                add("invalid_variable_name", "变量名不合法，请使用 1～64 个可显示字符。", expr["block_id"])
            if name not in env:
                add("undefined_variable", f"变量“{name}”还没有设置。", expr["block_id"])
                return info("unknown")
            return env[name]
        if kind == "text_join":
            values = [expression_info(item, env) for item in expr["items"]]
            constant = _constant(expr, env)
            return info("string", constant)
        if kind == "arithmetic":
            left, right = expression_info(expr["left"], env), expression_info(expr["right"], env)
            if left["type"] not in ("number", "unknown"):
                add("invalid_type", "数学运算只能使用数字。", expr["left"]["block_id"])
            if right["type"] not in ("number", "unknown"):
                add("invalid_type", "数学运算只能使用数字。", expr["right"]["block_id"])
            if expr["operator"] == "DIVIDE" and right.get("value", _UNKNOWN) == 0:
                add("division_by_zero", "除数不能为 0。", expr["right"]["block_id"])
            constant = _constant(expr, env)
            if constant is not _UNKNOWN and not _is_number(constant):
                add("invalid_number", "数学运算结果必须是有限数字。", expr["block_id"])
                constant = _UNKNOWN
            return info("number", constant)
        if kind == "not":
            operand = expression_info(expr["operand"], env)
            if operand["type"] not in ("boolean", "unknown"):
                add("condition_type", "逻辑非需要一个逻辑条件。", expr["block_id"])
            value = _constant(expr, env)
            return info("boolean", value)
        else:
            left, right = expression_info(expr["left"], env), expression_info(expr["right"], env)
            if kind == "logic" and (left["type"] not in ("boolean", "unknown") or right["type"] not in ("boolean", "unknown")):
                add("condition_type", "逻辑与/或两侧都需要逻辑条件。", expr["block_id"])
            if kind == "compare":
                if expr["operator"] in ("EQ", "NEQ"):
                    if left["type"] != "unknown" and right["type"] != "unknown" and left["type"] != right["type"]:
                        add("comparison_type", "比较两侧类型必须相同。", expr["block_id"])
                elif left["type"] not in ("number", "unknown") or right["type"] not in ("number", "unknown"):
                    add("comparison_type", "大小比较需要数值。", expr["block_id"])
            value = _constant(expr, env)
            return info("boolean", value)

    def count_value(raw: Any, env: dict[str, dict[str, Any]], block_id: str) -> tuple[int | None, int]:
        if isinstance(raw, int) and not isinstance(raw, bool):
            if not 0 <= raw <= 100:
                add("invalid_repeat", "重复次数必须为 0～100 的整数。", block_id)
            return raw, raw
        count = expression_info(raw, env)
        if count["type"] not in ("number", "unknown"):
            add("invalid_repeat", "重复次数必须是数字。", raw.get("block_id", block_id))
        value = count.get("value", _UNKNOWN)
        if value is not _UNKNOWN:
            if not _is_number(value) or int(value) != float(value) or not 0 <= int(value) <= 100:
                add("invalid_repeat", "重复次数必须为 0～100 的整数。", raw.get("block_id", block_id))
                return None, 100
            return int(value), int(value)
        return None, 100

    def inspect(body: list, env: dict[str, dict[str, Any]], depth=0) -> tuple[int, dict[str, dict[str, Any]]]:
        nonlocal instruction_count
        cost = 0
        current = dict(env)
        for command in body:
            instruction_count += 1
            check_id(command)
            op, bid = command["op"], command["block_id"]
            if depth > MAX_DEPTH:
                add("complexity", "积木嵌套不能超过 12 层。", bid)
                return MAX_STEPS + 1, current
            cost += 1
            if op == "set_velocity":
                limit = 180 if command["axis"] == "rotation" else 1
                if abs(command["value"]) > limit:
                    add("invalid_speed", f"该速度必须在 {-limit}～{limit} 范围内。", bid)
            if op == "set_variable":
                name = command["name"]
                if not _valid_variable_name(name):
                    add("invalid_variable_name", "变量名不合法，请使用 1～64 个可显示字符。", bid)
                current[name] = expression_info(command["value"], current)
            if op == "change_variable":
                name = command["name"]
                if not _valid_variable_name(name):
                    add("invalid_variable_name", "变量名不合法，请使用 1～64 个可显示字符。", bid)
                old = current.get(name)
                if old is None:
                    add("undefined_variable", f"变量“{name}”还没有设置。", bid)
                elif old["type"] not in ("number", "unknown"):
                    add("invalid_type", "math_change 只能修改数字变量。", bid)
                delta = expression_info(command["delta"], current)
                if delta["type"] not in ("number", "unknown"):
                    add("invalid_type", "变量增加值必须是数字。", command["delta"]["block_id"])
                old_value = _UNKNOWN if old is None else old.get("value", _UNKNOWN)
                delta_value = delta.get("value", _UNKNOWN)
                if _is_number(old_value) and _is_number(delta_value):
                    current[name] = info("number", float(old_value) + float(delta_value))
                else:
                    current[name] = info("number")
            if op in ("print", "screen_write"):
                expression_info(command["value"], current)
            if op == "udp_send":
                try:
                    IPv4Address(command["target_ip"])
                except ValueError:
                    add(
                        "invalid_ip",
                        "发送目标 IP 格式不正确。",
                        bid,
                    )

                expression_info(
                    command["message"],
                    current
                )

            if op == "udp_receive":
                try:
                    IPv4Address(command["source_ip"])
                except ValueError:
                    add(
                        "invalid_ip",
                        "接收来源 IP 格式不正确。",
                        bid,
                    )

                current[command["variable"]] = info("text")

            if op in ("if", "until"):
                if expression_info(command["condition"], current)["type"] not in ("boolean", "unknown"):
                    add("condition_type", "这里需要比较或逻辑条件。", bid)
            if op == "if":
                then_cost, then_env = inspect(command["then_body"], dict(current), depth + 1)
                else_cost, else_env = inspect(command["else_body"], dict(current), depth + 1)
                current = merge_env(then_env, else_env)
                cost += max(then_cost, else_cost)
            if op == "repeat":
                known_count, estimate = count_value(command["count"], current, bid)
                loop_env = _loop_env(command["body"], current)
                body_cost, _ = inspect(command["body"], loop_env, depth + 1)
                cost += (known_count if known_count is not None else estimate) * body_cost
                if known_count != 0:
                    current = loop_env
            if op == "until":
                entry = _constant(command["condition"], current)
                loop_env = _loop_env(command["body"], current)
                constant = _constant(command["condition"], loop_env)
                if constant is False:
                    add("infinite_loop", "“重复直到”的条件恒为假，会无限重复。", bid)
                elif entry is True:
                    add("skipped_loop", "条件已经为真，这个循环不会执行。", bid, "info")
                if constant is _UNKNOWN:
                    add("runtime_limit", "动态循环无法静态证明终止，受可配置迭代上限（默认1000次）、10000步和120秒保护；请检查变量变化方向。", bid, "warning")
                body_cost, _ = inspect(command["body"], loop_env, depth + 1)
                cost += body_cost * (0 if entry is True else 1000)
                if entry is not True:
                    current = loop_env
        return cost, current

    cost, _ = inspect(data["program"], {})
    if instruction_count > MAX_NODES or cost > MAX_STEPS:
        add("complexity", "程序过于复杂：最多 512 条积木指令、10000 次执行。", ir.start_block_id)

    # 小型数据流检查：分支合并、循环不动点，覆盖所有可能留下持续速度的路径。
    def velocity_states(body: list, states: set[frozenset], depth=0) -> set[frozenset]:
        if depth > MAX_DEPTH:
            return states
        for command in body:
            op = command["op"]
            if op == "set_velocity":
                axis = command["axis"]
                states = {frozenset(set(state) | {axis}) if command["value"] != 0
                          else frozenset(set(state) - {axis}) for state in states}
            elif op in ("stop", "move", "move_direction", "rotate", "goto", "home"):
                states = {frozenset()}
            elif op == "if":
                states = velocity_states(command["then_body"], states, depth + 1) | velocity_states(command["else_body"], states, depth + 1)
            elif op in ("repeat", "until"):
                if op == "repeat":
                    repeat_count = command["count"] if isinstance(command["count"], int) and not isinstance(command["count"], bool) else 9
                    for _ in range(min(repeat_count, 9)):
                        changed = velocity_states(command["body"], states, depth + 1)
                        if changed == states:
                            break
                        states = changed
                elif _constant(command["condition"]) is not True:
                    for _ in range(9):
                        changed = states | velocity_states(command["body"], states, depth + 1)
                        if changed == states:
                            break
                        states = changed
            elif op == "wait" and command["seconds"] > 10 and any(states):
                add("sustained_motion", "持续速度等待不能超过 10 秒，请缩短时间并添加停止。", command["block_id"])
        return states

    if any(velocity_states(data["program"], {frozenset()})):
        # 定位最后一个设置速度积木；分支上没有停止也不可放行。
        pending = list(data["program"])
        velocity_id = ir.start_block_id
        while pending:
            command = pending.pop(0)
            if command["op"] == "set_velocity" and command["value"]:
                velocity_id = command["block_id"]
            pending[0:0] = command.get("body", []) + command.get("then_body", []) + command.get("else_body", [])
        add("sustained_motion", "存在持续运动后未停止的执行路径，请添加“停止”积木。", velocity_id)

    return ValidationResult(valid=not any(i.severity in ("error", "critical") for i in issues), issues=issues)
