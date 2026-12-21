import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from app.agent.multi_agent import workers
from app.core.session_persistence import SqliteSessionStore
from app.main import app
from app.models.request import ChatRequest
from app.services import assistant_service as service
from app.services.completion import Task, current, paper_count


def papers(start, end):
    return {
        "source": "tavily",
        "results": [
            {"title": f"Study {n}", "url": f"https://arxiv.org/abs/2501.{n:05d}"}
            for n in range(start, end)
        ],
    }


@pytest.fixture
def store(monkeypatch, tmp_path):
    db = SqliteSessionStore(str(tmp_path / "session.db"))
    db.initialize()
    monkeypatch.setattr(service.session_persistence_manager, "sqlite_store", db)
    return db


@pytest.mark.asyncio
@pytest.mark.parametrize("extra,expected", [(0, "partial"), (4, "completed")])
async def test_graph_repair_only_missing(monkeypatch, store, extra, expected):
    queries = []
    prompts = []

    @tool
    def web_search(query: str) -> str:
        """Search a fixture."""
        queries.append(query)
        return json.dumps(papers(0, 6) if query == "first" else papers(5, 6 + extra))

    class Model:
        def bind_tools(self, tools):
            return self

        def with_structured_output(self, schema):
            async def review(messages):
                if schema.__name__ == "Decision":
                    return schema(
                        children=[
                            {
                                "id": "source" + str(len(queries)),
                                "goal": messages[-1].content.split("补充要求：")[1].split("\n")[0],
                                "tools": ["web_search"],
                                "deliverable": "原始论文链接",
                            }
                        ]
                    )
                count = len(json.loads(messages[-1].content)["sources"])
                return schema(papers=list(range(1, count + 1)) + [1, 999], missing=[])

            return Mock(ainvoke=review)

        async def ainvoke(self, messages):
            if messages[-1].type == "tool":
                return AIMessage(content="已找到十篇！ https://fake.invalid")
            prompts.append(messages[-1].content)
            query = "first" if not queries else "more"
            return AIMessage(
                content="",
                tool_calls=[{"name": "web_search", "args": {"query": query}, "id": query}],
            )

    monkeypatch.setattr(service.llm_factory, "create_chat_model", lambda **kw: Model())
    monkeypatch.setattr(workers, "_get_all_tools", AsyncMock(return_value=[web_search]))
    result = await service.query(ChatRequest(Id="alice", Question="帮我找十篇强化学习论文"))
    assert result["status"] == expected, result
    assert queries == ["first", "more"]
    assert "其余4篇" in prompts[1]
    assert result["answer"].count("https://") == 6 + extra
    assert "fake.invalid" not in result["answer"]
    assert ("还缺 4 篇" in result["answer"]) == (extra == 0)
    assert current.get() is None
    with store._get_conn() as conn:
        assert (
            conn.execute(
                "SELECT status FROM assistant_tasks WHERE task_id=?", (result["task_id"],)
            ).fetchone()[0]
            == expected
        )
    store.delete_session("alice")
    with store._get_conn() as conn:
        assert not conn.execute("SELECT * FROM assistant_tasks").fetchall()


def test_no_claim_without_evidence():
    assert paper_count("帮我查找12篇论文") == 12
    assert paper_count("列出二十篇论文") == 20
    goal = Task("查找十篇论文")
    goal.capture({"source": "mock", "results": papers(0, 2)["results"]})
    goal.capture(papers(0, 1))
    goal.capture({"results": [{"title": "same", "url": "https://arxiv.org/pdf/2501.00000v2.pdf"}]})
    assert len(goal.sources) == 1
    assert "十篇" not in goal.check("找到十篇", [])
    assert goal.status == "blocked"
    goal = Task("根据笔记对比 BNRM 和 NormBT")
    goal.check("已完成", [{"document": "1-BNRM_精读.md"}])
    assert goal.status == "partial" and goal.gaps == ["NormBT"]
    goal = Task("排查故障")
    goal.exhausted = True
    goal.check("结果", [])
    assert goal.reason == "budget_exhausted" and goal.status == "partial"


def test_no_phantom_attachment(store):
    client = TestClient(app)
    body = {"Id": "local", "Question": "请生成 Word 文件发给我"}
    data = client.post("/api/chat", json=body).json()["data"]
    assert data["status"] == "blocked"
    result = client.post("/api/chat", json={**body, "stream": True})
    frames = [json.loads(line[5:]) for line in result.text.splitlines() if line.startswith("data:")]
    assert frames[-1]["type"] == "done" and frames[-1]["data"]["status"] == "blocked"
    assert frames[0]["data"] == data["answer"]


@pytest.mark.asyncio
async def test_failure_and_cancel(monkeypatch, store):
    req = ChatRequest(Id="s", Question="你好")
    for error in [RuntimeError(), asyncio.CancelledError()]:
        monkeypatch.setattr(service.rag_agent_service, "query", AsyncMock(side_effect=error))
        if isinstance(error, RuntimeError):
            assert (await service.query(req))["status"] == "failed"
        else:
            with pytest.raises(asyncio.CancelledError):
                await service.query(req)
    with store._get_conn() as conn:
        assert [
            r[0] for r in conn.execute("SELECT status FROM assistant_tasks ORDER BY rowid")
        ] == ["failed", "cancelled"]


@pytest.mark.asyncio
async def test_audit_retries_once_then_keeps_supported_part(monkeypatch):
    model = Mock()
    model.with_structured_output.return_value.ainvoke = AsyncMock(
        return_value={
            "missing": ["缺少第二个指标"],
            "supported": "已确认 CPU 10%",
            "research_query": "公开的指标定义",
        }
    )
    monkeypatch.setattr(service.llm_factory, "create_chat_model", lambda **kw: model)
    task = Task("分别分析两个指标")
    assert (await task.audit("草稿", "CPU 10%", True))[1]
    answer, query = await task.audit("草稿", "CPU 10%", True)
    assert not query and task.status == "partial" and "10%" in answer
    assert task.attempts == 1


@pytest.mark.asyncio
async def test_legacy_stream_does_not_force_success(store, monkeypatch):
    async def fake(req):
        return {
            "answer": "未核实",
            "status": "partial",
            "missing": ["缺少指标"],
            "task_id": "t",
            "stop_reason": "budget_exhausted",
        }

    monkeypatch.setattr(service, "query", fake)
    response = TestClient(app).post("/api/aiops", json={})
    data = [
        json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")
    ][-1]
    assert data["diagnosis"]["status"] == data["status"] == "partial"


@pytest.mark.asyncio
async def test_paper_count_alone_cannot_satisfy_mixed_request():
    task = Task("结合我的BNRM笔记联网查找一篇论文")
    task.papers["example"] = (papers(0, 1)["results"][0], "摘要")
    await task.research_step([])
    assert task.status == "partial"
    assert "BNRM" in task.gaps[0]
