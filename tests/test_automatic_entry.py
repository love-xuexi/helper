"""Transport and strategy contract tests using no live providers."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.request import ChatRequest
from app.services import assistant_service as service
from app.tools.knowledge_tool import agent_kbs


@pytest.fixture
def routes(monkeypatch):
    calls = []
    monkeypatch.setattr(service.config, "router_model", "")

    async def ask(question, session_id, **options):
        calls.append(("chat", session_id, options.get("kb_ids")))
        return {"answer": "ok", "citations": [], "message_id": "answer"}

    async def stream(*args, **kwargs):
        result = await ask(*args, **kwargs)
        yield {"type": "content", "data": "ok"}
        yield {"type": "done", "data": result}

    def executor(kind):
        async def execute(question, session_id):
            calls.append((kind, session_id, agent_kbs.get(None)))
            yield {"type": "worker_start", "message": "internal"}
            yield {"type": "complete", "response": "ok"}

        return execute

    monkeypatch.setattr(service.rag_agent_service, "query", ask)
    monkeypatch.setattr(service.rag_agent_service, "query_stream", stream)
    monkeypatch.setattr(service.aiops_service, "execute", executor("plan"))
    monkeypatch.setattr(service.multi_agent_service, "execute", executor("multi"))
    return calls


def frames(response):
    assert response.status_code == 200
    assert "internal" not in response.text
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("你好", "chat"),
        ("BNRM 和 NormBT 有什么区别？", "chat"),
        ("先查告警再核对日志", "plan"),
        ("今天热搜第一是什么", "multi"),
        ("不要联网，介绍最新研究", "chat"),
    ],
)
def test_protocols(routes, text, expected):
    client = TestClient(app)
    body = {"Id": "test", "Question": text, "kb_ids": ["paper"]}
    data = client.post("/api/chat", json=body).json()["data"]
    assert data["status"] == ("blocked" if "热搜" in text else "completed")
    for path in ("/api/chat", "/api/chat_stream"):
        result = frames(client.post(path, json={**body, "stream": True}))
        assert [e["type"] for e in result] == ["content", "done"]
        assert result[-1]["data"]["answer"] == data["answer"]
    assert routes == [(expected, "test", ["paper"])] * 3


def test_legacy_auto_and_empty_task(routes):
    client = TestClient(app)
    for flag in (True, False):
        result = frames(client.post("/api/aiops", json={"task": "你好", "multi_agent": flag}))
        assert result[-1]["response"] == "ok"
    result = frames(client.post("/api/aiops", json={}))
    assert result[-1]["diagnosis"]["report"] == "ok"
    assert client.post("/api/chat", json={"Id": "a", "Question": " "}).status_code == 422
    assert [r[0] for r in routes] == ["chat", "chat", "plan"]


@pytest.mark.asyncio
async def test_router_fallback_and_scope(routes, monkeypatch):
    monkeypatch.setattr(service.config, "router_model", "small")
    classify = AsyncMock(side_effect=[{"strategy": "multi"}, ValueError("bad response")])
    model = Mock()
    model.with_structured_output.return_value.ainvoke = classify
    monkeypatch.setattr(service.llm_factory, "create_chat_model", lambda **kw: model)
    req = ChatRequest(Id="user", Question="综合多个方向", kb_ids=[])
    before = agent_kbs.get(None)
    await service.query(req)
    assert agent_kbs.get(None) == before
    await service.query(req)
    await service.query(req.model_copy(update={"allow_web": False}))
    assert classify.await_count == 2
    assert routes == [("multi", "user", []), ("chat", "user", []), ("chat", "user", [])]


@pytest.mark.asyncio
async def test_concurrent_scopes_and_local_notes(routes, monkeypatch):
    assert await service.choose(ChatRequest(Id="same", Question="搜索我的最新笔记")) == "chat"
    entered = asyncio.Event()
    observed = {}

    async def run(question, session_id):
        if session_id == "first":
            await entered.wait()
        else:
            entered.set()
        await asyncio.sleep(0)
        observed[session_id] = agent_kbs.get()
        yield {"type": "complete", "response": "ok"}

    monkeypatch.setattr(service.multi_agent_service, "execute", run)
    await asyncio.gather(
        service.query(ChatRequest(Id="first", Question="联网调研", kb_ids=["paper"])),
        service.query(ChatRequest(Id="second", Question="联网调研", kb_ids=[])),
    )
    assert observed == {"first": ["paper"], "second": []}
