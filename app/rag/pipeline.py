import asyncio
import re
import time
from typing import Literal, Protocol

from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

from app.config import config
from app.services.embedding_input_guard import compress_query_for_embedding

from .manager import manager, terms


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    kb_ids: list[Literal["paper", "aiops"]] | None = None
    retrieval_mode: Literal["bm25", "vector", "hybrid"] = config.kb_retrieval_mode
    top_k: int = Field(config.kb_top_k, ge=1, le=100)
    fetch_k: int = Field(config.kb_fetch_k, ge=1, le=200)
    enable_rerank: bool = config.rerank_enabled
    debug: bool = False


class BaseReranker(Protocol):
    async def rerank(self, query: str, documents: list[dict], top_k: int) -> list[dict]: ...


class NoOpReranker:
    async def rerank(self, query, documents, top_k):
        return documents[:top_k]


reranker: BaseReranker = NoOpReranker()


def fit_query(text, encoder):
    """Preserve incident identifiers while respecting the actual BGE tokenizer."""
    budget = 480
    while not encoder.fits(text):
        if budget < 1:
            raise ValueError("无法压缩检索问题")
        text = compress_query_for_embedding(text, max_tokens=budget)
        budget //= 2
    return text


def search(req):
    started = mark = time.perf_counter()
    timings = {}

    def lap(name):
        nonlocal mark
        now = time.perf_counter()
        timings[name] = round((now - mark) * 1000, 2)
        mark = now

    ids = list(
        dict.fromkeys(req.kb_ids if req.kb_ids is not None else config.kb_default_ids.split(","))
    )
    mode = req.retrieval_mode
    result = {
        "query": req.query,
        "retrieval_mode": mode,
        "chunks": [],
        "total": 0,
        "timing_ms": timings,
        "kb_ids": ids,
    }
    if not ids:
        return result
    with manager.lock:
        if any(k not in manager.states for k in ids):
            raise ValueError("知识库未就绪")
        if mode != "bm25" and not all(manager.stats(k)["status"] == "ready" for k in ids):
            if mode == "vector":
                raise ValueError("向量索引不可用")
            mode = result["retrieval_mode"] = "bm25"
            result["degraded"] = True
        rows = {x["chunk_id"]: x for k in ids for x in manager.states[k]["rows"]}
        n = max(req.fetch_k, req.top_k)
        rankings = {}
        if mode != "bm25":
            query = fit_query(req.query, manager.encoder)
            if query != req.query:
                result["retrieval_query"] = query
            vec = manager.encoder.encode([query])[0]
            lap("embedding")
            points = [
                p
                for k in ids
                for p in manager.client.query_points(
                    manager.states[k]["collection"], query=vec, limit=n, with_payload=False
                ).points
            ]
            rankings["vector"] = [
                (p.id, p.score) for p in sorted(points, key=lambda p: -p.score)[:n]
            ]
            lap("vector_search")
    if mode != "vector":
        words = terms(result.get("retrieval_query", req.query))
        scores = BM25Okapi([x["terms"] for x in rows.values()]).get_scores(words)
        rankings["bm25"] = sorted(
            ((i, float(s)) for i, s in zip(rows, scores, strict=True) if s > 0), key=lambda p: -p[1]
        )[:n]
        lap("bm25_search")
    candidates = {}
    for kind, ranking in rankings.items():
        for rank, (i, score) in enumerate(ranking, 1):
            x = candidates.setdefault(
                i,
                {"vector_score": None, "bm25_score": None, "rrf_score": 0.0, "rerank_score": None},
            )
            x[kind + "_score"] = score
            x[kind + "_rank"] = rank
            x["rrf_score"] += 1 / (config.kb_rrf_k + rank)

    # Prefer a representative result for each explicitly named document.
    def subject(name):
        return (
            re.sub(r"^\d+-", "", name.split("_精读")[0].removesuffix(".md"))
            .replace("_", " ")
            .lower()
        )

    explicit = {}
    if mode != "vector":
        for i in sorted(candidates, key=lambda j: -candidates[j]["rrf_score"]):
            name = rows[i]["document_name"]
            title = rows[i]["title"].strip().lower()
            leading = next(iter(terms(title)), "") if rows[i]["kb_id"] == "aiops" else ""
            if subject(name) in req.query.lower() or (
                leading
                and leading in words
                and len(leading) > 1
                and leading not in ("服务", "使用率")
            ):
                explicit.setdefault(name, i)
    seen = set()
    for i, x in sorted(
        candidates.items(),
        key=lambda pair: (pair[0] not in explicit.values(), -pair[1]["rrf_score"]),
    ):
        row = rows[i]
        v = x["vector_score"] or 0
        b = x["bm25_score"] or 0
        coverage = (
            len(set(words).intersection(row["terms"])) / max(1, len(set(words)))
            if mode != "vector"
            else 0
        )
        if (
            i not in explicit.values()
            and v < 0.61
            and not (
                b >= 2 and ((mode == "bm25" and coverage > 0.5) or (coverage >= 0.5 and v >= 0.49))
            )
        ):
            continue
        if row["content_hash"] in seen:
            continue
        seen.add(row["content_hash"])
        result["chunks"].append(
            dict(
                **{a: b for a, b in row.items() if a != "terms"},
                **x,
                id=i,
                document=row["document_name"],
                similarity=v,
                rank=len(seen),
            )
        )
    lap("fusion")
    timings["total"] = round((time.perf_counter() - started) * 1000, 2)
    result["total"] = len(seen)
    return result


async def retrieve(req):
    if req.enable_rerank and isinstance(reranker, NoOpReranker):
        raise ValueError("尚未配置重排序模型")
    result = await asyncio.to_thread(search, req)
    stage = reranker if req.enable_rerank else NoOpReranker()
    result["chunks"] = await stage.rerank(
        result.get("retrieval_query", req.query), result["chunks"], req.top_k
    )
    return result
