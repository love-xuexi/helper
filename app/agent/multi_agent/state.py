"""Serializable graph state and bounded task specifications."""

import operator
from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field

MAX_CHILDREN = 6
MAX_PARALLEL = 3


class Child(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,31}$")
    goal: str = Field(min_length=1, max_length=1200)
    deliverable: str = Field(min_length=1, max_length=500)
    tools: list[str] = Field(default_factory=list, max_length=12)
    kb_ids: list[Literal["paper", "aiops"]] | None = None
    depends_on: list[str] = Field(default_factory=list, max_length=MAX_CHILDREN)


class Decision(BaseModel):
    children: list[Child] = Field(max_length=MAX_CHILDREN)
    answer: str = Field(default="", description="无需委派且可以直接交付的最终答案，否则为空")


class WorkerResult(TypedDict):
    worker: str
    subtask: str
    result: str
    evidence: list[str]
    calls: list[str]
    failure: NotRequired[str]
    depends_on: NotRequired[list[str]]
    tools: NotRequired[list[str]]
    kb_ids: NotRequired[list[str]]


class MultiAgentState(TypedDict, total=False):
    task: str
    worker_results: Annotated[list[WorkerResult], operator.add]
    children: list[dict]
    final_report: str
    next: str
