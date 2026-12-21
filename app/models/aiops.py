"""
AIOps 请求和响应模型
"""

from typing import Any

from pydantic import BaseModel, Field


class AIOpsRequest(BaseModel):
    """AIOps 诊断请求"""

    session_id: str | None = Field(default="default", description="会话ID，用于追踪诊断历史")

    task: str | None = Field(
        default=None,
        description="自定义任务描述。留空时走默认告警诊断流程；有值时自动选择策略。",
    )

    multi_agent: bool = Field(
        default=False,
        description="旧版兼容字段，已忽略。",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "session_id": "session-123",
                "task": "分析当前系统的 CPU 使用情况并给出优化建议",
            }
        }


class AlertInfo(BaseModel):
    """告警信息"""

    alertname: str
    severity: str
    instance: str
    duration: str
    description: str | None = None


class DiagnosisResponse(BaseModel):
    """诊断响应（非流式）"""

    code: int = 200
    message: str = "success"
    data: dict[str, Any]

    class Config:
        json_schema_extra = {
            "example": {
                "code": 200,
                "message": "success",
                "data": {
                    "status": "completed",
                    "target_alert": {"alertname": "HighCPUUsage", "severity": "critical"},
                    "diagnosis": {
                        "root_cause": "数据库连接池耗尽",
                        "recommendations": ["扩容数据库连接池", "优化SQL查询"],
                    },
                },
            }
        }
