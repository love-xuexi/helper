"""
AIOps 智能运维接口
"""

import json

from fastapi import APIRouter
from loguru import logger
from sse_starlette.sse import EventSourceResponse

from app.models.aiops import AIOpsRequest
from app.models.request import ChatRequest
from app.services import assistant_service

router = APIRouter()


@router.post("/aiops")
async def diagnose_stream(request: AIOpsRequest):
    """兼容旧客户端的 SSE 接口。忽略模式标志，空任务默认诊断，返回 report 和 complete。"""
    session_id = request.session_id or "default"
    task = (request.task or "").strip()

    async def event_generator():
        try:
            result = await assistant_service.query(
                ChatRequest(
                    Id=session_id,
                    Question=task or "分析当前系统告警并生成诊断报告",
                    kb_ids=None if task else ["aiops"],
                )
            )
            answer = result["answer"]
            report = {"type": "report", "stage": "final_report", "report": answer}
            terminal = {"type": "complete", "stage": "complete", "response": answer}
            terminal.update({k: result[k] for k in ("status", "stop_reason", "missing", "task_id")})
            if not task:
                terminal["diagnosis"] = {"status": result["status"], "report": answer}
            for item in (report, terminal):
                yield {"event": "message", "data": json.dumps(item, ensure_ascii=False)}
        except Exception as e:
            logger.error(f"[会话 {session_id}] AIOps 诊断流式响应异常: {e}", exc_info=True)
            yield {
                "event": "message",
                "data": json.dumps(
                    {"type": "error", "stage": "exception", "message": f"诊断异常: {str(e)}"},
                    ensure_ascii=False,
                ),
            }

    return EventSourceResponse(event_generator())
