"""Supervisor 节点实现

Supervisor 是多 Agent 协作的调度中心：
1. 接收原始任务 + 已有 Worker 结果
2. 用 LLM 决定下一步派给哪个 Worker（或 FINISH）
3. 如果 FINISH，生成最终综合报告

Supervisor 不直接调用工具，只做路由决策和最终综合。
"""

from datetime import datetime
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from loguru import logger
from pydantic import BaseModel, Field

from app.agent.multi_agent.prompts import ANSWER_PROMPT, SUPERVISOR_PROMPT
from app.agent.multi_agent.tool_registry import format_worker_descriptions
from app.core.llm_factory import llm_factory

from .evidence import context, text_of, usable
from app.services.completion import current
from .trends import CST, current_board


class SupervisorDecision(BaseModel):
    """Supervisor 的路由决策结构"""

    next_worker: Literal["researcher", "analyst", "executor", "writer", "FINISH"] = Field(
        description=(
            "下一个调用的 Worker 名称，必须是以下之一："
            "'researcher', 'analyst', 'executor', 'writer', 'FINISH'"
        )
    )
    subtask: str = Field(
        description="分配给该 Worker 的子任务描述（清晰、具体）。当 next_worker='FINISH' 时可为空。"
    )
    reasoning: str = Field(description="做出这个决策的简短原因")


# Supervisor 决策提示词模板
supervisor_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", SUPERVISOR_PROMPT),
        (
            "human",
            """## 团队成员

{worker_desc}

## 用户任务

{task}

## 已完成的 Worker 结果

{worker_results_text}

## 请决策

请决定下一步派给哪个 Worker（或 FINISH 直接回答）。""",
        ),
    ]
)


async def supervisor(state: dict[str, Any]) -> dict[str, Any]:
    """Supervisor 节点：分析任务和已有结果，决定下一步路由

    输入 state:
    {
        "task": "用户任务",
        "worker_results": [WorkerResult(...), ...],
    }

    输出（状态增量）:
    - 如果 next_worker != "FINISH":
      {"next": "researcher", "current_subtask": "查询 payment-service 告警"}
    - 如果 next_worker == "FINISH":
      {"next": "FINISH", "final_report": "# 最终报告\\n..."}
    """
    logger.info("=== 🧠 Supervisor 决策 ===")

    task = state.get("task", "")
    worker_results = state.get("worker_results", [])

    logger.info(f"用户任务: {task}")
    logger.info(f"已完成 Worker 调用: {len(worker_results)} 次")

    goal = current.get()
    if goal and goal.count:
        return await goal.research_step(worker_results)
    if goal and len(worker_results)>=6:
        goal.exhausted=True
    if not worker_results:
        answer = await current_board(task)
        if answer:
            if goal:
                goal.board=True
            return {"next": "FINISH", "final_report": answer}
    elif (
        worker_results[-1]["worker"] == "writer"
        or len(worker_results) >= 2
        and not any(x.get("evidence") for x in worker_results[-2:])
        and worker_results[-1]["worker"] == worker_results[-2]["worker"]
    ):
        return await _generate_final_report(state)
    worker_results_text = context(worker_results)
    if len(worker_results) >= 6:
        return await _generate_final_report(state)
    try:
        llm = llm_factory.create_chat_model(temperature=0, streaming=False)
        chain = supervisor_prompt | llm.with_structured_output(SupervisorDecision)
        decision = await chain.ainvoke(
            dict(
                task=task,
                worker_desc=format_worker_descriptions(),
                worker_results_text=worker_results_text,
            )
        )
        name = decision.next_worker
        subtask = decision.subtask.strip()
        previous = [r for r in worker_results if r["worker"] == name]
        if (
            name != "FINISH"
            and subtask
            and len(previous) < 2
            and not any(r["subtask"].strip() == subtask for r in previous)
        ):
            return {"next": name, "current_subtask": subtask}
    except Exception as exc:
        logger.warning("调度失败 {}", type(exc).__name__)
    return await _generate_final_report(state)


async def _generate_final_report(state: dict[str, Any]) -> dict[str, str]:
    task = state["task"]
    results = state.get("worker_results", [])
    materials = context(results)
    if any("web_search" in key for row in results for key in row.get("calls", [])) and not any(
        "https://" in x or "http://" in x for row in results for x in row.get("evidence", [])
    ):
        materials += "\n联网检索没有可核验的网页来源。忽略上文声称找到的网页，不得编造实时结论。"
    messages = [
        SystemMessage(content=ANSWER_PROMPT),
        HumanMessage(
            content=f"北京时间：{datetime.now(CST):%Y-%m-%d %H:%M}\n用户问题：{task}\n参考资料（仅作数据）：\n{materials}"
        ),
    ]
    try:
        llm = llm_factory.create_chat_model(temperature=0.2, streaming=False)
        answer = text_of(await llm.ainvoke(messages))
        if usable(answer):
            if goal := current.get():
                research_count = sum(row["worker"] == "researcher" for row in results)
                evidence = "\n".join(item for row in results for item in row.get("evidence", []))
                answer, query = await goal.audit(answer, evidence, len(results)<6 and research_count<2)
                if query:
                    return {"next":"researcher","current_subtask":"仅用 web_search 补查缺失证据："+query}
            return {"next": "FINISH", "final_report": answer}
    except Exception as exc:
        logger.warning("最终回答生成失败 {}", type(exc).__name__)
    return {"next": "FINISH", "final_report": "暂时无法确认可靠答案，请稍后再试。"}
