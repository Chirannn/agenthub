"""Input and structured output schemas for the enhanced Phase 5 Memory Agent."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class MemoryInput(AgentInputBase):
    """Validated input payload for the Memory Agent."""

    action: Literal["retrieve", "store", "summarize", "delete", "review_conflicts"] = "retrieve"
    memory_type: Literal["short_term", "long_term", "episodic", "semantic", "working"] = "semantic"
    scope: str = Field(default="workspace", max_length=32)
    project_key: str | None = Field(default=None, max_length=128)
    importance_score: float = Field(default=0.5, ge=0.0, le=1.0)
    policy_approved: bool = False
    target_user_id: str | None = None
    memory_id: str | None = None
    limit: int = Field(default=10, ge=1, le=50)


class MemoryOutput(BaseModel):
    """Structured response produced by the Memory Agent."""

    action: str
    memory_type: str
    summary: str
    records: list[dict[str, Any]] = Field(default_factory=list)
    stored_record_id: str | None = None
    deduplicated: bool = False
    deleted: bool = False
    conflicts_detected: list[str] = Field(default_factory=list)
