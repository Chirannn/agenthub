"""Schemas for the Phase 6 intelligent Tool Agent."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class ToolInput(AgentInputBase):
    """Input schema supporting discovery, intelligent tool selection, and execution."""

    action: Literal["discover", "select", "recommend", "execute"] = "discover"
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    category: str | None = None
    explicitly_approved: bool = False
    approval_id: str | None = None
    idempotency_key: str | None = None
    summarize_with_llm: bool = False


class ToolOutput(BaseModel):
    """Structured output returned by Tool Agent."""

    action: str
    available_tools: list[dict[str, Any]] = Field(default_factory=list)
    recommended_tools: list[dict[str, Any]] = Field(default_factory=list)
    selected_tool: str | None = None
    executed_tool: str | None = None
    execution_id: str | None = None
    tool_result: dict[str, Any] = Field(default_factory=dict)
    approval_required: bool = False
    approval_id: str | None = None
    missing_requirements: list[str] = Field(default_factory=list)
    summary: str = ""
