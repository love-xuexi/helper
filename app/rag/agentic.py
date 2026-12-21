"""Request-local retrieval planning, coverage checks and bounded retries."""

import asyncio
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from loguru import logger
from pydantic import BaseModel, Field

from app.config import config
from app.rag.ingestion import FILES

FOLLOW = re.compile(
    r"^(?:请|那|再)?(?:继续|上一个问题|刚才|上一条|这两篇|这篇|它们?|这个|再详细|详细一点|展开讲|补充一下|加一列|还有呢|为什么会这样)"
)
LOCAL = re.compile(r"笔记|知识库|本地文档|我的论文")
SKIP = re.compile(
    r"^(你好呀?|您好|在吗|早上好|晚安|谢谢你?|多谢|再见|你叫什么|你是谁|hello|hi|thanks|ok)[呀啊吗哦呢!！。？?~\s]*$|^(翻译|润色|只回复|给我讲个笑话)",
    re.I,
)
TOPICS = {
    "paper": r"奖励|偏好|强化学习|过程监督|论文|策略模型|reward|RLHF|DPO|GRPO|PRM|Bradley.Terry",
    "aiops": r"CPU|磁盘|内存|运维|告警|故障|服务不可用|服务器|响应慢|响应缓慢|延迟|排查|disk|memory|超时",
}
# Ordered like the fixed ingestion manifest. Match named targets, not every
# mention of the broader research area (e.g. Reward Hacking).
TARGETS = {
    "paper": ("BNRM", "Inference-Time Reward Hacking", "Reward Under Attack", "NormBT", "GenPRM"),
    "aiops": ("CPU", "磁盘", "内存", "服务不可用", "响应缓慢"),
}


class Intent(BaseModel):
    sources: list[Literal["paper", "aiops"]]
    query: str = Field(max_length=400)


def allowed(question, ids):
    scope = list(dict.fromkeys(ids if ids is not None else config.kb_default_ids.split(",")))
    if re.search(
        r"(不要|不查|不用|禁用|关闭)(再)?(查|使用|检索)?(我的)?(笔记|知识库)|只(用|查)网页",
        question,
    ):
        return []
    for label, key in [("论文", "paper"), ("运维", "aiops")]:
        if re.search(
            rf"(只|仅)(允许)?(看|用|查|参考|根据|检索|限于?)?(我的)?{label}(库|笔记|知识库|文档)",
            question,
        ):
            scope = [k for k in scope if k == key]
    return scope


def targets(text):
    normalized = re.sub(r"[-_\s]", "", text.lower())
    return [
        (k, name, doc)
        for k, names in TARGETS.items()
        for name, doc in zip(names, FILES[k], strict=True)
        if re.sub(r"[-_\s]", "", name.lower()) in normalized
    ]


async def plan(text, ids, model):
    if not ids or (SKIP.search(text) and not LOCAL.search(text)):
        return [], text
    topics = {k for k, _, _ in targets(text)}
    topics.update(k for k, p in TOPICS.items() if re.search(p, text, re.I))
    if topics:
        return [k for k in ids if k in topics], text
    if LOCAL.search(text):
        return ids, text
    # Ambiguous questions are decided by the chat model. No tool permissions
    # are inferred from model output.
    try:
        async with asyncio.timeout(6):
            decision = await model.with_structured_output(Intent).ainvoke(
                [
                    SystemMessage(
                        content="只规划本地检索。paper 仅含奖励模型论文，aiops 仅含 CPU、磁盘、内存、服务不可用和慢响应排障。无关问题 sources 返回空列表。query 是不改变原意的独立查询词。"
                    ),
                    HumanMessage(content=text[:1500]),
                ]
            )
            intent = Intent.model_validate(decision)
            return [k for k in ids if k in intent.sources], intent.query.strip() or text
    except Exception as exc:
        logger.debug("检索规划不可用，回退原查询 {}", type(exc).__name__)
        return ids, text


@dataclass
class RetrievalRun:
    options: dict = field(default_factory=dict)
    cache: dict = field(default_factory=dict)
    citations: list = field(default_factory=list)
    retries: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def search(self, client, text, ids):
        if not ids:
            return []
        async with self.lock:
            return await self._search(client, text, ids)

    async def _search(self, client, text, ids):
        async def fetch(query, scope):
            key = (query.strip().casefold(), tuple(sorted(scope)))
            if key not in self.cache:
                result = await client.retrieve(query=query, kb_ids=scope, **self.options)
                self.cache[key] = [c for c in result.chunks if c.dataset_id in scope]
            return self.cache[key]

        wanted = targets(text)
        rows = list(await fetch(text, ids))
        for kb, name, doc in wanted:
            if kb not in ids or any(c.document_name == doc for c in rows):
                continue
            if self.retries >= 2:
                break
            if (name.casefold(), (kb,)) not in self.cache:
                self.retries += 1
            try:
                extra = await fetch(name, [kb])
            except Exception as exc:
                logger.warning("补查失败 {}", type(exc).__name__)
                continue
            rows.extend(c for c in extra if c.document_name == doc)
        unique = {(c.dataset_id, c.chunk_id): c for c in rows}
        if wanted:
            # Reserve one slot per named document before filling remaining slots.
            docs = {doc for _, _, doc in wanted}
            named_kbs = {kb for kb, _, _ in wanted}
            unique = {
                key: chunk
                for key, chunk in unique.items()
                if chunk.document_name in docs
                or (
                    chunk.dataset_id not in named_kbs
                    and re.search(TOPICS[chunk.dataset_id], text, re.I)
                )
            }
        ordered = list(unique.values())
        first = {}
        for c in ordered:
            first.setdefault(c.document_name, c)
        return (list(first.values()) + [c for c in ordered if first[c.document_name] is not c])[
            : self.options.get("top_k", config.kb_top_k)
        ]


current_run: ContextVar[RetrievalRun | None] = ContextVar("retrieval_run", default=None)
