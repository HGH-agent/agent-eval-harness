"""数据结构定义：任务、轨迹、运行结果、判分。"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Layer(str, Enum):
    """任务分层：决定通过率分开统计，不混成一个总平均。"""

    FACT = "fact"
    JOIN = "join"
    TREND = "trend"
    ATTRIBUTION = "attribution"
    BOUNDARY = "boundary"


class Expectation(BaseModel):
    """一条用例的期望。"""

    model_config = ConfigDict(extra="forbid")

    type: Literal["result_match", "attribution", "behavior"]
    value: Any = None
    abs_tol: float = Field(default=0.01, ge=0)
    rel_tol: float = Field(default=0.0, ge=0)
    required_tables: list[str] = Field(default_factory=list)
    required_columns: list[str] = Field(default_factory=list)


class TaskCase(BaseModel):
    """任务集里的一条用例。"""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,40}$")
    question: str = Field(min_length=4)
    layer: Layer
    expect: Expectation
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None


class TraceStep(BaseModel):
    """执行轨迹中的一步。过程指标全部从轨迹里算。"""

    step: int = Field(ge=0)
    name: str
    sql: str | None = None
    error: str | None = None
    latency_ms: int | None = Field(default=None, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cost_cny: float = Field(default=0.0, ge=0)


class RunResult(BaseModel):
    """一次用例运行的最终结果 + 完整轨迹。"""

    run_id: str
    case_id: str
    answer: Any = None
    trace: list[TraceStep] = Field(default_factory=list)
    ok: bool = True
    error: str | None = None

    def total_cost(self) -> float:
        return sum(s.cost_cny for s in self.trace)

    def total_latency_ms(self) -> int:
        return sum(s.latency_ms or 0 for s in self.trace)


class Score(BaseModel):
    """一条用例的判分。三路分开存，才能算一致率。"""

    case_id: str
    run_id: str
    rule_pass: bool | None = None
    judge_score: float | None = Field(default=None, ge=0.0, le=1.0)
    human_score: float | None = Field(default=None, ge=0.0, le=1.0)
    notes: str | None = None
