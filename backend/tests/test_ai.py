import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import analyzer
from app.ai.analyzer import analyze_program
from app.main import app


def robot_ir(*instructions):
    return {
        "version": 1,
        "robot_id": "robot_01",
        "start_block_id": "start",
        "program": [{"block_id": f"block-{index}", **instruction} for index, instruction in enumerate(instructions)],
    }


class FakeResponse:
    def __init__(self, content: str, status_error: bool = False):
        self._content = content
        self._status_error = status_error
        self.status_code = 500 if status_error else 200

    def raise_for_status(self):
        if self._status_error:
            raise httpx.HTTPStatusError("bad status", request=httpx.Request("POST", "https://example.test"), response=httpx.Response(self.status_code))

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


class FakeAsyncClient:
    response = FakeResponse('{"status":"ok","summary":"程序结构清楚","issues":[]}')
    error: Exception | None = None
    requests = []

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, headers, json):
        type(self).requests.append({"url": url, "headers": headers, "json": json})
        if self.error:
            raise self.error
        return self.response


@pytest.fixture(autouse=True)
def clean_ai_env(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
    monkeypatch.setenv("DEEPSEEK_TIMEOUT_SECONDS", "20")
    FakeAsyncClient.response = FakeResponse('{"status":"ok","summary":"程序结构清楚","issues":[]}')
    FakeAsyncClient.error = None
    FakeAsyncClient.requests = []


def test_no_key_falls_back_to_local_rules():
    result = asyncio_run(analyze_program(robot_ir({"op": "stop"})))
    assert result.source == "local"
    assert result.model is None
    assert result.summary == "AI服务未配置，当前显示本地规则检查结果。"


def asyncio_run(awaitable):
    import asyncio
    return asyncio.run(awaitable)


def test_deepseek_json_output_and_block_id_preserved(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(analyzer.httpx, "AsyncClient", FakeAsyncClient)
    FakeAsyncClient.response = FakeResponse(
        '{"status":"warning","summary":"建议增加距离判断","issues":[{"severity":"warning","block_id":"block-1","type":"path_risk","message":"前进前未判断前方距离","reason":"距离传感器未参与条件","suggestion":"前进前加入前方距离比较"}]}'
    )

    result = asyncio_run(analyze_program(robot_ir(
        {"op": "set_speed", "value": 0.3},
        {"op": "move", "direction": "forward", "distance_m": 1.0},
        {"op": "stop"},
    )))

    assert result.source == "deepseek"
    assert result.model == "deepseek-v4-flash"
    assert result.issues[0].block_id == "block-1"
    request = FakeAsyncClient.requests[0]["json"]
    assert request["response_format"] == {"type": "json_object"}
    assert request["thinking"] == {"type": "disabled"}
    assert request["max_tokens"] <= 1500
    assert "workspace" not in request["messages"][1]["content"]


def test_invalid_json_falls_back(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(analyzer.httpx, "AsyncClient", FakeAsyncClient)
    FakeAsyncClient.response = FakeResponse("not json")

    result = asyncio_run(analyze_program(robot_ir({"op": "stop"})))

    assert result.source == "local"
    assert result.summary == "AI服务暂时不可用，已切换至本地规则检查。"


def test_timeout_falls_back(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(analyzer.httpx, "AsyncClient", FakeAsyncClient)
    FakeAsyncClient.error = httpx.ConnectTimeout("timeout")

    result = asyncio_run(analyze_program(robot_ir({"op": "stop"})))

    assert result.source == "local"
    assert result.summary == "AI服务暂时不可用，已切换至本地规则检查。"


def test_validator_error_does_not_call_deepseek(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setattr(analyzer.httpx, "AsyncClient", FakeAsyncClient)

    result = asyncio_run(analyze_program(robot_ir({"op": "set_speed", "value": 2.0})))

    assert result.source == "local"
    assert result.status == "error"
    assert not FakeAsyncClient.requests


def test_api_analyze_program_responds_without_key():
    with TestClient(app) as client:
        response = client.post("/api/ai/analyze-program", json={"robot_id": "robot_01", "program": robot_ir({"op": "stop"})})
        assert response.status_code == 200
        data = response.json()
        assert data["source"] == "local"
        assert data["model"] is None
