"""Input and structured output schemas for the Analysis Agent."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class AnalysisInput(AgentInputBase):
    """Validated input payload for the Analysis Agent."""

    analysis_mode: Literal[
        "comparative",
        "swot",
        "data_interpretation",
        "logical_evaluation",
        "decision_support",
    ] = "comparative"
    evidence_data: list[Any] = Field(default_factory=list)


class AnalysisOutput(BaseModel):
    """Structured analytical output separating evidence from conclusions."""

    mode: str
    conclusions: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    patterns: list[str] = Field(default_factory=list)
    trade_offs: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    summary: str
