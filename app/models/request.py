"""请求数据模型

定义 API 请求的 Pydantic 模型
"""

from typing import Literal
from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """对话请求"""

    id: str = Field(..., description="会话 ID", alias="Id")
    question: str = Field(..., description="用户问题", alias="Question")

    stream: bool = False
    allow_web: bool = True
    kb_ids: list[Literal["paper", "aiops"]] | None = None
    retrieval_mode: Literal["hybrid", "bm25", "vector"] | None = None
    top_k: int | None = Field(None, ge=1, le=100)
    enable_rerank: Literal[False] = Field(False, description="尚未配置重排序模型")

    @field_validator("question")
    @classmethod
    def require_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("请输入问题")
        return value

    def retrieval_options(self):
        return self.model_dump(include={"kb_ids", "retrieval_mode", "top_k"}, exclude_none=True)

    class Config:
        populate_by_name = True
        json_schema_extra = {"example": {"Id": "session-123", "Question": "什么是向量数据库？"}}


class ClearRequest(BaseModel):
    """清空会话请求"""

    session_id: str = Field(..., description="会话 ID", alias="sessionId")

    class Config:
        populate_by_name = True


class RenameSessionRequest(BaseModel):
    """重命名会话请求"""

    title: str = Field(..., description="新标题", alias="title", min_length=1, max_length=100)

    class Config:
        populate_by_name = True


class FeedbackRequest(BaseModel):
    """反馈评价请求"""

    session_id: str = Field(..., description="会话 ID", alias="sessionId")
    message_id: str = Field(..., description="消息 ID", alias="messageId")
    rating: str = Field(..., description="评价: like / dislike", alias="rating")
    question: str | None = Field("", description="用户原始提问", alias="question")
    answer: str | None = Field("", description="AI 回答内容", alias="answer")
    feedback_tags: list[str] | None = Field(
        None, description="负反馈标签列表", alias="feedbackTags"
    )
    feedback_description: str | None = Field(
        "", description="详细描述", alias="feedbackDescription"
    )
    chunk_ids: list[str] | None = Field(None, description="关联知识片段 ID 列表", alias="chunkIds")
    # 用户隔离钩子：当前开发阶段为空字符串，后续接入用户体系后由前端传入
    user_id: str | None = Field("", description="用户 ID", alias="userId")

    class Config:
        populate_by_name = True
        json_schema_extra = {
            "example": {
                "sessionId": "session-123",
                "messageId": "msg-456",
                "rating": "dislike",
                "question": "寿险投保规则是什么？",
                "answer": "根据参考资料...",
                "feedbackTags": ["回答不准确", "逻辑不清晰"],
                "feedbackDescription": "回答中提到的体检标准和实际不符",
                "chunkIds": ["859cffd18e948c98"],
                "userId": "",
            }
        }


class UploadUrlRequest(BaseModel):
    """通过 URL 上传文档请求"""

    kb_id: str = Field(..., description="目标知识库 ID", alias="kbId")
    file_url: str = Field(..., description="文件 URL", alias="fileUrl")
    auto_parse: bool = Field(True, description="是否自动解析", alias="autoParse")

    class Config:
        populate_by_name = True


class BugReportRequest(BaseModel):
    """Bug 上报请求（表单字段，实际接口使用 Form）"""

    reporter: str = Field("anonymous", description="上报人", alias="reporter")
    category: str = Field(
        ..., description="分类: 检索问题/生成问题/模型配置问题/其他", alias="category"
    )
    title: str = Field(..., description="Bug 标题", alias="title")
    content: str = Field(..., description="Bug 详细描述", alias="content")
    session_id: str = Field("", description="关联会话 ID", alias="sessionId")
    query: str = Field("", description="当时的用户问题", alias="query")
    answer: str = Field("", description="当时的 AI 回答", alias="answer")

    class Config:
        populate_by_name = True


class BugStatusUpdateRequest(BaseModel):
    """Bug 状态更新请求"""

    status: str = Field(..., description="新状态: 待处理/处理中/已解决/已关闭", alias="status")

    class Config:
        populate_by_name = True
