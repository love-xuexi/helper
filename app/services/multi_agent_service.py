"""Run dynamic delegation, retaining the existing history and SSE contracts."""

from collections.abc import AsyncGenerator
from typing import Any
from uuid import uuid4

from loguru import logger

from app.agent.multi_agent import build_multi_agent_graph
from app.core.session_persistence import session_persistence_manager
from app.rag.agentic import current_run
from app.services.completion import current


class MultiAgentService:
    """多 Agent 协作服务（主助手动态委派）"""

    def __init__(self):
        """初始化服务"""
        self.checkpointer = session_persistence_manager.checkpointer
        self.graph = build_multi_agent_graph(checkpointer=self.checkpointer)
        logger.info("多 Agent 协作服务初始化完成")

    def configure_checkpointer(self, checkpointer: Any) -> None:
        """重新配置 checkpointer 并重建图"""
        self.checkpointer = checkpointer
        self.graph = build_multi_agent_graph(checkpointer=checkpointer)

    async def execute(
        self, user_input: str, session_id: str = "default"
    ) -> AsyncGenerator[dict[str, Any], None]:
        logger.info(f"[多Agent 会话 {session_id}] 开始执行任务: {user_input}")

        try:
            # 发送开始事件
            yield {"type": "start", "stage": "multi_agent_start", "task": user_input}

            # 初始化状态
            initial_state = {
                "task": user_input,
                "worker_results": [],
                "children": [],
                "final_report": "",
                "next": "",
            }

            # Worker results use an append reducer. Isolate each run from old evidence.
            config_dict = {"configurable": {"thread_id": f"{session_id}:{uuid4().hex}"}}
            final_report = ""
            worker_results = []

            # 流式执行图
            async for event in self.graph.astream(
                input=initial_state, config=config_dict, stream_mode="updates"
            ):
                for node_name, node_output in event.items():
                    logger.info(f"[多Agent] 节点 '{node_name}' 输出事件")

                    if node_name == "supervisor":
                        final_report = node_output.get("final_report") or final_report
                        for child in node_output.get("children", []):
                            yield {
                                "type": "supervisor_route",
                                "next_worker": child["id"],
                                "subtask": child["goal"],
                            }
                    elif node_name == "batch":
                        for row in node_output["worker_results"]:
                            worker_results.append(row)
                            yield {
                                "type": "worker_complete",
                                "worker": row["worker"],
                                "result": row["result"],
                                "failure": row.get("failure"),
                            }

            if goal := current.get():
                run = current_run.get()
                failed = [row for row in worker_results if row.get("failure")]
                if failed and not goal.status and not goal.audited:
                    if len(failed) == len(worker_results):
                        goal.stop("blocked", "children_failed", "未取得子任务结果")
                        final_report = "没有取得可核实的子任务结果，请稍后再试。"
                    else:
                        goal.stop("partial", "child_failed", "部分资料未能获取")
                        final_report = "部分资料未能获取。\n" + final_report
                final_report = goal.check(final_report, run.citations if run else [])

            # 持久化：存为 multi_agent 格式，前端按 type==='multi_agent' 还原执行流程
            try:
                routes = []
                for wr in worker_results:
                    worker = wr.get("worker", "")

                    routes.append(
                        {
                            "worker": worker,
                            "depends_on": wr.get("depends_on", []),
                            "failure": wr.get("failure"),
                            "tools": wr.get("tools", []),
                            "workerName": worker,
                            "workerEmoji": "🤖",
                            "subtask": wr.get("subtask", ""),
                            "result": wr.get("result", ""),
                        }
                    )
                session_persistence_manager.upsert_multi_agent_session(
                    session_id=session_id,
                    task=user_input,
                    routes=routes,
                    report=final_report,
                )
                logger.info(
                    f"[多Agent 会话 {session_id}] 任务已持久化（{len(routes)} 轮 Worker 调用）"
                )
            except Exception as persist_err:
                logger.error(f"[多Agent 会话 {session_id}] 持久化失败: {persist_err}")

            # 发送报告事件
            if final_report:
                yield {
                    "type": "report",
                    "stage": "final_report",
                    "message": "最终报告已生成",
                    "report": final_report,
                }

            # 发送完成事件
            yield {
                "type": "complete",
                "stage": "complete",
                "message": "多 Agent 任务执行完成",
                "response": final_report,
            }

            logger.info(f"[多Agent 会话 {session_id}] 任务执行完成")

        except Exception as e:
            logger.error(f"[多Agent 会话 {session_id}] 任务执行失败: {e}", exc_info=True)
            yield {
                "type": "error",
                "stage": "error",
                "message": f"多 Agent 任务执行出错: {str(e)}",
            }


multi_agent_service = MultiAgentService()
