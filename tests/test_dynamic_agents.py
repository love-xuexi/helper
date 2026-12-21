"""Deterministic A4 scheduling tests without remote providers."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from app.agent.multi_agent import build_multi_agent_graph, workers
from app.agent.multi_agent.state import Child, Decision
from app.core.llm_factory import llm_factory
from app.tools.knowledge_tool import agent_kbs


def child(name, **kwargs):
    return Child(id=name, goal="独立任务" + name, deliverable="证据", **kwargs)


def batch(*children):
    return {"children": [c.model_dump() for c in children], "worker_results": []}


@pytest.mark.parametrize(
    "children",
    [
        [child("a"), child("a")],
        [child("a", depends_on=["a"])],
        [child("a", depends_on=["b"]), child("b", depends_on=["a"])],
        [child("a", depends_on=["x"])],
        [child("a", tools=["restart_service"])],
        [child("a", tools=["create_agent"])],
        [
            child("a", tools=["retrieve_knowledge"]),
            child("b", depends_on=["a"], tools=["web_search"]),
        ],
        [child("a", tools=["retrieve_knowledge", "web_search"])],
        [child("a" + str(n)) for n in range(7)],
    ],
)
def test_invalid_dispatch(children):
    with pytest.raises(ValueError):
        workers.validate(children, [])


def test_scope_and_accumulated_budget():
    token = agent_kbs.set(["paper"])
    try:
        with pytest.raises(ValueError):
            workers.validate([child("a", kb_ids=["aiops"])], [])
        with pytest.raises(ValueError):
            workers.validate([child("a")], [{"worker": str(i)} for i in range(6)])
    finally:
        agent_kbs.reset(token)


@pytest.mark.asyncio
async def test_parallel_limit_and_dependency(monkeypatch):
    active = set()
    peak = 0
    release = asyncio.Event()
    finished = set()

    async def run(c, parents, *args):
        nonlocal peak
        active.add(c.id)
        peak = max(peak, len(active))
        if len(active) == 3:
            release.set()
        await release.wait()
        if c.id == "merge":
            assert {"a", "b"} <= finished
            assert [p["worker"] for p in parents] == ["a", "b"]
        await asyncio.sleep(0)
        active.remove(c.id)
        finished.add(c.id)
        return {"worker": c.id, "result": "ok"}

    monkeypatch.setattr(workers, "run_child", run)
    state = batch(child("merge", depends_on=["a", "b"]), *[child(n) for n in "abcd"])
    out = await asyncio.wait_for(workers.execute_batch(state), 2)
    assert peak == 3 and len(finished) == 5
    assert [r["worker"] for r in out["worker_results"]] == ["merge", "a", "b", "c", "d"]


@pytest.mark.asyncio
async def test_independent_results_survive(monkeypatch):
    monkeypatch.setattr(workers, "_get_all_tools", AsyncMock(return_value=[]))
    model = Mock(ainvoke=AsyncMock(return_value=AIMessage(content="独立结果")))
    monkeypatch.setattr(llm_factory, "create_chat_model", lambda **kw: model)
    out = await workers.execute_batch(
        batch(child("bad", tools=["web_search"]), child("ok"), child("blocked", depends_on=["bad"]))
    )
    bad, good, blocked = out["worker_results"]
    assert bad["failure"] == "tool_unavailable"
    assert blocked["failure"] == "dependency_failed"
    assert good["result"] == "独立结果" and model.ainvoke.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("disable", [True, False])
async def test_cancellation_drains_inflight(monkeypatch, tmp_path, disable):
    marker = tmp_path / "disabled"
    monkeypatch.setattr(workers, "disabled_marker", lambda: marker)
    started = asyncio.Event()
    stopped = []

    async def wait(c, *args):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.append(c.id)

    monkeypatch.setattr(workers, "run_child", wait)
    task = asyncio.create_task(
        workers.execute_batch(batch(child("a"), child("b", depends_on=["a"])))
    )
    await asyncio.wait_for(started.wait(), 1)
    if disable:
        marker.touch()
    else:
        task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 2)
    assert stopped == ["a"]


@pytest.mark.asyncio
@pytest.mark.parametrize("n", [0, 1, 3])
async def test_dynamic_graph(monkeypatch, n):
    model = Mock()
    model.with_structured_output.return_value.ainvoke = AsyncMock(
        side_effect=[
            Decision(children=[child(name) for name in "abc"[:n]], answer="" if n else "直接答复"),
            Decision(children=[]),
        ]
    )
    model.ainvoke = AsyncMock(return_value=AIMessage(content="已核对"))
    monkeypatch.setattr(llm_factory, "create_chat_model", lambda **kw: model)
    result = await build_multi_agent_graph().ainvoke({"task": "摘要", "worker_results": []})
    assert len(result["worker_results"]) == n
    assert result["final_report"] == ("已核对" if n else "直接答复")
    assert model.ainvoke.await_count == (n + 1 if n else 0)


@pytest.mark.asyncio
async def test_multiple_batches_use_declared_dependencies(monkeypatch):
    model = Mock()
    model.with_structured_output.return_value.ainvoke = AsyncMock(
        side_effect=[
            Decision(children=[child("a"), child("b")]),
            Decision(children=[child("c", depends_on=["a"])]),
            Decision(children=[]),
        ]
    )

    async def respond(messages):
        text = messages[-1].content
        if "目标：独立任务c" in text:
            assert "RESULT-a" in text and "RESULT-b" not in text
        return AIMessage(content="RESULT-" + text.split("目标：独立任务")[-1][0])

    model.ainvoke = respond
    monkeypatch.setattr(llm_factory, "create_chat_model", lambda **kw: model)
    result = await build_multi_agent_graph().ainvoke({"task": "检查", "worker_results": []})
    assert [r["worker"] for r in result["worker_results"]] == ["a", "b", "c"]
    assert result["worker_results"][-1]["result"] == "RESULT-c"
