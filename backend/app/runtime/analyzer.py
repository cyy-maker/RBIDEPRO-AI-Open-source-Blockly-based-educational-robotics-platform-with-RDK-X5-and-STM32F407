import json
import os
from typing import Any

import httpx
from pydantic import ValidationError

from app.runtime.schemas import RuntimeAnalysisResponse, RuntimeDiagnosis
from app.models.ir import StrictModel


class RuntimeModelResponse(StrictModel):
    status: str
    summary: str
    diagnosis: list[RuntimeDiagnosis]


RUNTIME_SYSTEM_PROMPT = """你是华光智能机器人运行诊断助手。用户主要为中小学生。
你会结合 Robot IR、后台聚合后的运行统计和异常事件，解释机器人为什么可能出现碰撞、
卡住、路径异常、重复运动或运行超时，并给出简洁、可理解、可操作的建议。

Telemetry 已经被后台聚合，不要要求更多原始数据。不要声称看到了图像、真实视频或未提供的传感器。
证据不足时请使用“根据当前运行数据，可能……”。

你只能分析和解释，不能控制机器人、启动或停止机器人、绕过 Validator 或修改安全限制。
只返回合法 JSON 对象，不返回 Markdown，不返回 ``` 代码块，不返回额外说明。JSON 示例：
{"status":"warning","summary":"本次运行接近障碍物","diagnosis":[{"severity":"warning","type":"path","block_id":"block-1","message":"机器人前方距离过小","reason":"运行摘要显示最小前方距离低于安全阈值","suggestion":"减少前进距离，或在前进前加入距离判断"}]}
status 只能为 normal、warning、error；diagnosis severity 只能为 info、warning、error、critical。
diagnosis type 只能为 collision、stuck、path、program、sensor、other。只使用输入中存在的 block_id，无法定位则为 null。
"""


def _status_from(items: list[RuntimeDiagnosis]) -> str:
    if any(item.severity in ("error", "critical") for item in items):
        return "error"
    return "warning" if any(item.severity == "warning" for item in items) else "normal"


def local_runtime_analysis(run_summary: dict[str, Any], message: str | None = None) -> RuntimeAnalysisResponse:
    trigger = run_summary.get("trigger", {})
    trigger_type = str(trigger.get("type", "FINISHED"))
    block_id = trigger.get("block_id") if isinstance(trigger.get("block_id"), str) else None
    mapping = {
        "COLLISION": ("error", "collision", "检测到机器人发生碰撞。", "运行摘要显示碰撞事件或受力传感器出现非零值。", "检查对应积木的移动距离和方向，必要时减小距离或增加避障判断。"),
        "REPEATED_COLLISION": ("critical", "collision", "短时间内出现多次碰撞。", "本地检测到多次碰撞触发。", "先停止测试，调整路径或距离后再运行。"),
        "STUCK": ("warning", "stuck", "机器人疑似卡住。", "运行中目标存在，但最近一段时间位置变化很小。", "检查是否被障碍物挡住，或把目标点移动到更开阔的位置。"),
        "OBSTACLE_TOO_CLOSE": ("warning", "sensor", "机器人距离障碍物过近。", "距离传感器最小值低于安全阈值。", "在靠近障碍物前减速、停止或重新规划路径。"),
        "NO_PROGRESS": ("warning", "path", "机器人到目标的距离没有明显减少。", "goto 或移动过程中，目标距离长时间没有改善。", "检查目标坐标是否被障碍物阻挡。"),
        "EXCESSIVE_ROTATION": ("warning", "program", "机器人持续快速旋转。", "运行摘要显示旋转速度持续偏高。", "检查转向角度和循环条件，避免反复旋转。"),
        "PROGRAM_TIMEOUT": ("error", "program", "程序运行时间过长。", "本地检测到程序超过合理运行时长。", "缩短循环次数或增加明确的停止条件。"),
        "FINISHED": ("info", "program", "程序已运行结束。", "未检测到需要立即处理的严重异常。", "可以观察轨迹是否符合预期，再逐步增加传感器判断。"),
    }
    severity, kind, text, reason, suggestion = mapping.get(trigger_type, mapping["FINISHED"])
    diagnosis = [RuntimeDiagnosis(severity=severity, type=kind, block_id=block_id, message=text, reason=reason, suggestion=suggestion)]
    return RuntimeAnalysisResponse(
        status=_status_from(diagnosis),
        summary=message or text,
        diagnosis=diagnosis,
        source="local",
        model=None,
        run_id=str(run_summary.get("run_id")),
    )


def parse_runtime_json(content: str, run_id: str, allowed_block_ids: set[str]) -> RuntimeAnalysisResponse:
    if not isinstance(content, str) or len(content) > 100_000:
        raise ValueError("AI 返回内容过大或格式不合法")
    parsed = RuntimeModelResponse.model_validate_json(content)
    if parsed.status not in ("normal", "warning", "error"):
        raise ValueError("AI status 不合法")
    data = parsed.model_dump()
    data["run_id"] = run_id
    data["source"] = "deepseek"
    data["model"] = None
    for item in data["diagnosis"]:
        if item["block_id"] not in allowed_block_ids:
            item["block_id"] = None
    fixed = RuntimeAnalysisResponse.model_validate(data)
    status = _status_from(fixed.diagnosis)
    order = {"normal": 0, "warning": 1, "error": 2}
    if order[status] > order[fixed.status]:
        fixed.status = status
    return fixed


async def analyze_runtime(run_summary: dict[str, Any]) -> RuntimeAnalysisResponse:
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key:
        return local_runtime_analysis(run_summary, "AI服务未配置，当前显示本地运行诊断。")
    payload = {
        "run_id": run_summary["run_id"],
        "robot_id": run_summary["robot_id"],
        "duration_s": run_summary["duration_s"],
        "program": run_summary["program"],
        "summary": run_summary["summary"],
        "trigger": run_summary["trigger"],
        "recent_events": run_summary.get("recent_events", []),
    }
    allowed_block_ids = {item.get("block_id") for item in payload["program"] if isinstance(item, dict) and isinstance(item.get("block_id"), str)}
    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
    try:
        timeout_seconds = float(os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "20"))
        if timeout_seconds <= 0:
            timeout_seconds = 20
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds, connect=min(5, timeout_seconds))) as client:
            response = await client.post(
                base_url + "/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": model, "messages": [{"role": "system", "content": RUNTIME_SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))}],
                    "response_format": {"type": "json_object"}, "max_tokens": 1200,
                    "stream": False, "thinking": {"type": "disabled"}},
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            if not content:
                raise ValueError("AI 返回为空")
        result = parse_runtime_json(content, run_summary["run_id"], allowed_block_ids)
        return RuntimeAnalysisResponse(**result.model_dump(exclude={"model"}), model=model)
    except (httpx.HTTPStatusError, httpx.RequestError, ValidationError, ValueError, TypeError, KeyError, IndexError):
        return local_runtime_analysis(run_summary, "AI服务暂时不可用，已切换至本地运行诊断。")
