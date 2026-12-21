import asyncio
import json
from graphlib import TopologicalSorter

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.prebuilt import ToolNode
from loguru import logger

from app.agent.mcp_client import get_mcp_client_with_retry
from app.agent.multi_agent.prompts import CHILD_PROMPT
from app.agent.multi_agent.state import MAX_CHILDREN, MAX_PARALLEL, Child
from app.agent.multi_agent.tool_registry import permitted, scope
from app.core.llm_factory import llm_factory
from app.tools import get_current_time, retrieve_knowledge
from app.tools.knowledge_tool import agent_kbs
from app.weixin import profile
from app.wx_callback import request_key
from app.wx_usage import ledger

from .evidence import context, evidence_for, text_of, usable


async def _get_all_tools() -> list:
    """获取全部可用工具（本地 + MCP），供各 Worker 筛选"""
    local_tools = [get_current_time, retrieve_knowledge]
    try:
        async with asyncio.timeout(15):
            mcp_client = await get_mcp_client_with_retry()
            mcp_tools = await mcp_client.get_tools()
    except Exception as exc:
        logger.warning("MCP discovery unavailable {}", type(exc).__name__)
        return local_tools
    return local_tools + mcp_tools


async def run_tools(llm, tools, messages, previous, evidence, calls, reserved=None):
    if not tools:
        text = text_of(await llm.ainvoke(messages))
        return text if usable(text) else ""
    bound = llm.bind_tools(tools)
    node = ToolNode(tools, handle_tool_errors=True)
    seen = (
        reserved
        if reserved is not None
        else {key for row in previous for key in row.get("calls", [])}
    )
    allowed_names = {tool.name for tool in tools}
    for _ in range(3):
        response = await bound.ainvoke(messages)
        if not response.tool_calls:
            text = text_of(response)
            if usable(text):
                return text
            break
        pending = []
        for call in response.tool_calls:
            if call["name"] not in allowed_names:
                continue
            ids = sorted(scope()) if call["name"] == "retrieve_knowledge" else []
            key = json.dumps([call["name"], call["args"], ids], sort_keys=True, ensure_ascii=False)
            if key in seen or len(calls) >= 6:
                continue
            seen.add(key)
            calls.append(key)
            pending.append(call)
        if not pending:
            break
        # Every assistant tool call in the conversation must have exactly one tool response.
        messages.append(
            response.model_copy(update={"tool_calls": pending, "additional_kwargs": {}})
        )
        async with asyncio.timeout(55):
            output = await node.ainvoke({"messages": messages})
        for msg in output["messages"]:
            item = evidence_for(msg)
            if item and item not in evidence:
                evidence.append(item)
            messages.append(msg)
        if len(calls) >= 6:
            break
    messages.append(
        HumanMessage(content="请直接给出已核实的结果和来源。没有证据时说明缺口，禁止继续计划。")
    )
    text = text_of(await llm.ainvoke(messages))
    return text if usable(text) else ""


def validate(children, previous):
    if len(children) + len(previous) > MAX_CHILDREN:
        raise ValueError("child limit")
    ids = {c.id for c in children}
    old = {r["worker"] for r in previous}
    if len(ids) != len(children) or ids & old:
        raise ValueError("duplicate id")
    goals = {r.get("subtask", "").strip().casefold() for r in previous if not r.get("failure")}
    graph = TopologicalSorter()
    for child in children:
        if child.goal.casefold() in goals:
            raise ValueError("duplicate task")
        goals.add(child.goal.casefold())
        if set(child.tools) - permitted() or set(child.kb_ids or []) - scope():
            raise ValueError("permission denied")
        if set(child.depends_on) - (ids | old):
            raise ValueError("missing dependency")
        graph.add(child.id, *child.depends_on)
    graph.prepare()
    # Validate information flow across the entire dependency chain.
    sources = {r["worker"]: set(r.get("kb_ids", [])) for r in previous}
    specs = {c.id: c for c in children}
    while graph.is_active():
        for name in graph.get_ready():
            if name in specs:
                child = specs[name]
                inherited = set().union(*(sources[d] for d in child.depends_on))
                ids = scope() if child.kb_ids is None else set(child.kb_ids)
                if inherited - ids:
                    raise ValueError("dependency exceeds scope")
                if "retrieve_knowledge" in child.tools:
                    if not ids:
                        raise ValueError("no knowledge scope")
                    inherited.update(ids)
                if inherited and any(t.startswith("web_search") for t in child.tools):
                    raise ValueError("private context cannot feed web search")
                sources[name] = inherited
            graph.done(name)


async def run_child(child, parents, available, reserved):
    ids = sorted(scope()) if child.kb_ids is None else child.kb_ids
    row = {
        "worker": child.id,
        "subtask": child.goal,
        "depends_on": child.depends_on,
        "tools": child.tools,
        "kb_ids": ids,
        "evidence": [],
        "calls": [],
        "result": "",
    }
    if any(r.get("failure") for r in parents):
        return {**row, "failure": "dependency_failed"}
    if set(child.tools) - available.keys():
        return {**row, "failure": "tool_unavailable"}
    if "retrieve_knowledge" not in child.tools:
        row["kb_ids"] = sorted({k for parent in parents for k in parent.get("kb_ids", [])})
    token = agent_kbs.set(ids)
    try:
        messages = [
            SystemMessage(content=CHILD_PROMPT),
            HumanMessage(
                content=f"目标：{child.goal}\n交付：{child.deliverable}\n依赖资料：{context(parents)}"
            ),
        ]
        model = llm_factory.create_chat_model(temperature=0, streaming=False)
        async with asyncio.timeout(90):
            row["result"] = await run_tools(
                model,
                [available[t] for t in dict.fromkeys(child.tools)],
                messages,
                parents,
                row["evidence"],
                row["calls"],
                reserved,
            )
        if child.tools and not row["evidence"]:
            row["failure"] = "no_tool_evidence"
        elif not row["result"] and not row["evidence"]:
            row["failure"] = "empty"
    except Exception as exc:
        row["failure"] = type(exc).__name__
    finally:
        agent_kbs.reset(token)
    return row


def disabled_marker():
    key = request_key.get()
    if key:
        with ledger() as db:
            row = db.execute("SELECT account FROM calls WHERE id=?", (key,)).fetchone()
        if row and row["account"] != "@owner":
            return profile(row["account"]).with_suffix(".disabled")
    return None


async def execute_batch(state):
    children = [Child.model_validate(c) for c in state["children"]]
    previous = state.get("worker_results", [])
    validate(children, previous)
    marker = disabled_marker()
    if marker and marker.exists():
        raise asyncio.CancelledError("account disabled")
    results = {r["worker"]: r for r in previous}
    reserved = {key for r in previous if not r.get("failure") for key in r.get("calls", [])}
    local = [get_current_time, retrieve_knowledge]
    remote = any(set(c.tools) - {t.name for t in local} for c in children)
    tools = await _get_all_tools() if remote else local
    available = {t.name: t for t in tools if t.name in permitted()}
    pending = {c.id: c for c in children}
    active = {}
    try:
        while pending or active:
            if marker and marker.exists():
                raise asyncio.CancelledError("account disabled")
            for name, c in list(pending.items()):
                if len(active) >= MAX_PARALLEL:
                    break
                if set(c.depends_on) <= results.keys():
                    parents = [results[d] for d in c.depends_on]
                    job = asyncio.create_task(run_child(c, parents, available, reserved))
                    active[job] = name
                    del pending[name]
            done, _ = await asyncio.wait(
                active, timeout=0.5 if marker else None, return_when=asyncio.FIRST_COMPLETED
            )
            for job in done:
                results[active.pop(job)] = job.result()
    finally:
        for job in active:
            job.cancel()
        await asyncio.gather(*active, return_exceptions=True)
    return {"worker_results": [results[c.id] for c in children]}
