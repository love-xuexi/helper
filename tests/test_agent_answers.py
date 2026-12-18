import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool

from app.agent.multi_agent.evidence import context
from app.agent.multi_agent.supervisor import _generate_final_report
from app.agent.multi_agent.trends import CST, render_board, requested_count
from app.agent.multi_agent.workers import run_tools
from app.core.llm_factory import llm_factory


def test_hot_chart():
    assert requested_count("你知道今天的热搜是哪个吗，最热的新闻") == 1
    assert requested_count("百度热搜前五") == 5
    for q in ("昨天的热搜", "微博热搜第一", "全网最热的新闻", "今天体育热搜", "分析热搜"):
        assert not requested_count(q)
    now = datetime(2026, 1, 2, 13, tzinfo=CST)
    card = dict(
        updateTime=int(now.timestamp()),
        content=[
            dict(isTop=True, index=0, word="置顶"),
            dict(index=0, word="实际榜首", hotScore="12345"),
            dict(index=1, word="第二条"),
        ],
    )
    page = "<!--s-data:" + json.dumps(dict(data=dict(cards=[card]))) + "-->"
    result = render_board(page, 1, now)
    assert "实际榜首" in result and "置顶" not in result and "12,345" in result
    assert render_board(page, 1, now + timedelta(hours=2)) is None


@pytest.mark.asyncio
async def test_follow_up_tool_calls_and_dedup():
    actual = []

    @tool
    def web_search(query: str) -> str:
        """Search."""
        actual.append(query)
        return json.dumps(
            {
                "source": "tavily",
                "results": [{"url": "https://example.org/" + query, "title": query}],
            }
        )

    seq = iter(["a", "b", "b"])

    class Model:
        def bind_tools(self, tools):
            return SimpleNamespace(ainvoke=self.plan)

        async def plan(self, messages):
            q = next(seq)
            return AIMessage(
                content="现在让我再搜",
                tool_calls=[dict(name="web_search", args=dict(query=q), id=q)],
            )

        async def ainvoke(self, messages):
            return AIMessage(content="可核验结论")

    evidence = []
    # ToolNode needs the LangGraph runtime used by the production workers.
    from langgraph.graph import END, START, StateGraph

    from app.agent.multi_agent.state import MultiAgentState

    async def worker(state):
        result = await run_tools(
            Model(), [web_search], [HumanMessage(content="test")], [], evidence, []
        )
        return {"final_report": result}

    graph = StateGraph(MultiAgentState)
    graph.add_node("worker", worker)
    graph.add_edge(START, "worker")
    graph.add_edge("worker", END)
    result = (await graph.compile().ainvoke({"task": "test"}))["final_report"]
    assert result == "可核验结论"
    assert actual == ["a", "b"]
    assert "https://example.org/b" in context(
        [dict(worker="researcher", result="x" * 900, evidence=evidence)]
    )


@pytest.mark.asyncio
async def test_no_internal_report_on_failure(monkeypatch):
    class Model:
        async def ainvoke(self, messages):
            assert "source-link" in messages[-1].content
            return AIMessage(content="# 任务执行报告\n内部记录")

    monkeypatch.setattr(llm_factory, "create_chat_model", lambda **kwargs: Model())
    r = await _generate_final_report(
        dict(
            task="用户问题",
            worker_results=[dict(worker="writer", result="内部记录", evidence=["source-link"])],
        )
    )
    assert "内部记录" not in r["final_report"]
