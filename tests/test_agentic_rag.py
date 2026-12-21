import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.models.request import ChatRequest
from app.rag.agentic import RetrievalRun, allowed, plan
from app.rag.ingestion import FILES
from app.services import assistant_service
from app.services.kb_api_client import LocalKbClient, RetrievalResult, RetrievedChunk
from app.tools import knowledge_tool


def chunk(index, kb="paper"):
    return RetrievedChunk(
        content="sample", chunk_id=f"{kb}-{index}", dataset_id=kb, document_name=FILES[kb][index]
    )


@pytest.mark.asyncio
async def test_missing_document_retry_and_cached_concurrent_call():
    first, second = chunk(0), chunk(3)
    client = SimpleNamespace(
        retrieve=AsyncMock(
            side_effect=[
                RetrievalResult(chunks=[first, first, chunk(1, "aiops")]),
                RetrievalResult(chunks=[first, second]),
            ]
        )
    )
    run = RetrievalRun()
    results = await asyncio.gather(
        *[run.search(client, "对比BNRM 和 NormBT", ["paper"]) for _ in range(2)]
    )
    assert results == [[first, second]] * 2
    assert client.retrieve.await_count == 2
    assert client.retrieve.await_args.kwargs == {"query": "NormBT", "kb_ids": ["paper"]}


@pytest.mark.asyncio
async def test_retry_budget_and_failure_keep_evidence():
    client = SimpleNamespace(
        retrieve=AsyncMock(
            side_effect=[RetrievalResult(chunks=[chunk(0)]), RuntimeError(), RetrievalResult()]
        )
    )
    run = RetrievalRun()
    result = await run.search(client, "BNRM NormBT GenPRM Reward Under Attack", ["paper"])
    assert result == [chunk(0)]
    assert client.retrieve.await_count == 3


@pytest.mark.asyncio
async def test_planner_can_skip_or_rewrite_but_not_widen():
    model = Mock()
    decide = AsyncMock(
        side_effect=[
            {"sources": [], "query": ""},
            {"sources": ["paper", "aiops"], "query": "过程奖励"},
        ]
    )
    model.with_structured_output.return_value.ainvoke = decide
    assert await plan("你好", ["paper"], model) == ([], "你好")
    assert await plan("什么是快排", ["paper"], model) == ([], "什么是快排")
    assert await plan("怎样给中间步骤打分", ["paper"], model) == (["paper"], "过程奖励")
    assert allowed("只查论文库", ["aiops"]) == []
    assert allowed("不要查知识库", None) == []
    assert decide.await_count == 2


@pytest.mark.asyncio
async def test_agent_tool_sources_and_disabled(monkeypatch):
    client = LocalKbClient()
    lookup = AsyncMock(return_value=RetrievalResult(chunks=[chunk(0), chunk(0, "aiops")]))
    monkeypatch.setattr(client, "retrieve", lookup)
    monkeypatch.setattr(knowledge_tool, "kb_api_client", client)

    async def execute(question, session_id):
        await knowledge_tool.retrieve_knowledge.ainvoke({"query": "BNRM"})
        yield {"type": "complete", "response": "资料"}

    monkeypatch.setattr(assistant_service.multi_agent_service, "execute", execute)
    for ids in (["paper"], []):
        result = await assistant_service.query(
            ChatRequest(Id="s", Question="联网调研BNRM", kb_ids=ids)
        )
        assert [c["kb_id"] for c in result["citations"]] == ids
    assert lookup.await_count == 1


@pytest.mark.asyncio
async def test_failed_rewrite_keeps_selected_scope():
    model = Mock()
    model.with_structured_output.return_value.ainvoke = AsyncMock(side_effect=TimeoutError())
    assert await plan("怎样给中间步骤打分", ["paper"], model) == (["paper"], "怎样给中间步骤打分")
