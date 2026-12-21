from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app.config import config
from app.main import app
from app.rag.manager import manager
from app.services.rag_agent_service import rag_agent_service


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    old = config.qdrant_path
    config.qdrant_path = str(tmp_path_factory.mktemp("store") / "qdrant")
    try:
        with TestClient(app) as c:
            yield c
    finally:
        config.qdrant_path = old


def test_kbs(client):
    assert len(client.get("/api/knowledge-bases").json()["data"]) == 2
    for kb in ["aiops", "paper"]:
        assert len(client.get(f"/api/knowledge-bases/{kb}/docs").json()["data"]) == 5
        assert client.get(f"/api/knowledge-bases/{kb}/stats").json()["data"]["status"] == "ready"
    assert client.get("/static/retrieval.html").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_search(client):
    for k, q in [("paper", "GenPRM"), ("aiops", "CPU 使用率达到95%怎么排查？")]:
        for m in ["vector", "bm25", "hybrid"]:
            data = client.post(
                "/api/kb/retrieve", json={"query": q, "kb_ids": [k], "retrieval_mode": m}
            ).json()["data"]
            assert {x["kb_id"] for x in data["chunks"]} == {k}, (k, m)
    assert client.post("/api/kb/retrieve", data={"query": "CPU", "kb_ids": "aiops"}).json()["data"][
        "chunks"
    ]
    for kw in [{"enable_rerank": True}, {"kb_ids": ["oops"]}]:
        assert client.post("/api/kb/retrieve", json=dict(query="CPU", **kw)).status_code == 422
    assert not client.post("/api/kb/retrieve", json={"query": "什么是快速排序？"}).json()["data"][
        "chunks"
    ]


def test_rebuild(client, monkeypatch):
    old = manager.states["paper"]
    assert client.post("/api/knowledge-bases/aiops/rebuild").status_code == 200
    assert manager.states["paper"] is old
    monkeypatch.setattr(config, "kb_paper_dir", "missing-folder")
    assert client.post("/api/knowledge-bases/paper/rebuild").status_code == 503
    assert manager.states["paper"] is old


def test_chat(client, monkeypatch):
    monkeypatch.setattr(rag_agent_service, "model", FakeListChatModel(responses=["test"]))
    monkeypatch.setattr(rag_agent_service, "agent", None)
    monkeypatch.setattr(rag_agent_service, "_agent_initialized", False)
    body = {"Id": str(uuid4()), "Question": "BNRM 如何缓解 Reward Hacking？", "kb_ids": ["paper"]}
    data = client.post("/api/chat", json=body).json()
    assert data["data"]["citations"][0]["kb_id"] == "paper", data
    stream = client.post("/api/chat_stream", json=body).text
    assert "BNRM" in stream and "done" in stream and "test" in stream

    def forbidden(*a):
        raise AssertionError("unexpected embedding")

    monkeypatch.setattr(manager.encoder, "encode", forbidden)
    data = client.post("/api/chat", json={**body, "kb_ids": []}).json()["data"]
    assert data["answer"] == "test" and not data["citations"]


def test_a0_scope_and_followup(client):
    def search(question, ids):
        body = {"query": question, "kb_ids": ids, "retrieval_mode": "hybrid", "top_k": 5}
        result = client.post("/api/kb/retrieve", json=body).json()["data"]
        return {row["document_name"] for row in result["chunks"]}

    both = ["paper", "aiops"]
    question = "BNRM 和 NormBT 有什么区别？"
    assert search(question, both) == {"1-BNRM_精读.md", "5-NormBT_精读.md"}
    assert not search(question, ["aiops"])
    assert not search("什么是快速排序？", both)
    # Current raw retrieval false positive. A2 should resolve intent before retrieval.
    assert search("上一个问题继续", both) == {"5-NormBT_精读.md"}


def test_a2_chat_followup(client, monkeypatch):
    monkeypatch.setattr(rag_agent_service, "model", FakeListChatModel(responses=["test"]))
    monkeypatch.setattr(rag_agent_service, "agent", None)
    monkeypatch.setattr(rag_agent_service, "_agent_initialized", False)
    sid = str(uuid4())

    def ask(q, ids):
        return client.post("/api/chat", json={"Id": sid, "Question": q, "kb_ids": ids}).json()[
            "data"
        ]

    both = ["paper", "aiops"]
    with monkeypatch.context() as patch:

        def forbidden(*args):
            pytest.fail("unexpected embedding")

        patch.setattr(manager.encoder, "encode", forbidden)
        assert "哪个问题" in ask("上一个问题继续", both)["answer"]
        assert ask("你好", both)["answer"] == "test"
        assert not ask("解释CPU", [])["citations"]
    for question in ["BNRM 和 NormBT 有什么区别？", "加一列局限性"]:
        result = ask(question, both)
        assert {c["document"] for c in result["citations"]} == {
            "1-BNRM_精读.md",
            "5-NormBT_精读.md",
        }
    restricted = ask("继续", ["aiops"])
    assert not restricted["citations"] and "没有找到" in restricted["answer"]


def test_incremental_restart_and_degraded(tmp_path, monkeypatch):

    import numpy as np

    import app.rag.manager as module

    calls = []

    class SmallEncoder:
        def fits(self, s):
            return len(s) < 512

        def encode(self, texts):
            calls.extend(texts)
            return [np.ones(config.embedding_dimensions).tolist() for _ in texts]

    monkeypatch.setattr(module, "Encoder", SmallEncoder)
    monkeypatch.setattr(config, "qdrant_path", str(tmp_path / "vectors"))
    for k, names in module.FILES.items():
        monkeypatch.setattr(config, f"kb_{k}_dir", str(tmp_path))
        for n in names:
            (tmp_path / n).write_text("# 标题\n" + n, encoding="utf8")
    m = module.Manager()
    m.start()
    assert len(calls) == 10
    m.close()
    calls.clear()
    m.start()
    assert not calls
    old = m.states["aiops"]
    (tmp_path / module.FILES["paper"][0]).write_text("# 变更\n新内容", encoding="utf8")
    m.build("paper")
    assert len(calls) == 1 and m.states["aiops"] is old
    m.close()

    def fail():
        raise RuntimeError("offline")

    monkeypatch.setattr(module, "Encoder", fail)
    m.start()
    assert m.stats("paper")["status"] == "bm25_only"
    m.close()


def test_markdown_split_budget(client):
    from app.rag.ingestion import split

    source = (
        "# CPU 故障处理\n\n" + "服务 CPU 使用率过高，需要排查日志、指标、线程池和下游依赖。" * 200
    )
    chunks = list(split(source, 500, 80, manager.encoder.fits))
    assert len(chunks) > 1
    assert all(
        section == "CPU 故障处理" and manager.encoder.fits(section + "\n" + body)
        for section, body in chunks
    )
    assert "服务 CPU 使用率过高" in chunks[0][1]


def test_long_query_compression(client):
    from app.rag.pipeline import fit_query

    query = (
        "普通上下文" * 800
        + " 服务 order-api CPU 99% timeout HTTP 503 service unavailable 错误码 E5002"
    )
    safe = fit_query(query, manager.encoder)
    assert safe != query and manager.encoder.fits(safe)
    assert all(word in safe for word in ("CPU", "503", "order-api"))


@pytest.mark.asyncio
async def test_rerank_candidate_window(monkeypatch):
    from unittest.mock import AsyncMock

    from app.rag import pipeline

    candidates = [{"id": i} for i in range(20)]

    def recall(req):
        assert req.fetch_k == 20
        return {"chunks": candidates, "retrieval_query": "CPU"}

    stage = AsyncMock()
    stage.rerank.return_value = candidates[::-1][:2]
    monkeypatch.setattr(pipeline, "search", recall)
    monkeypatch.setattr(pipeline, "reranker", stage)
    data = await pipeline.retrieve(
        pipeline.Search(query="长问题 CPU", top_k=2, fetch_k=20, enable_rerank=True)
    )
    stage.rerank.assert_awaited_once_with("CPU", candidates, 2)
    assert data["chunks"] == [{"id": 19}, {"id": 18}]
