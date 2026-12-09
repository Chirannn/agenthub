"""Shared schemas for agent descriptors and agent-to-agent communication."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


@dataclass(slots=True)
class AgentDescriptor:
    """Static metadata describing a specialized AgentHub agent role."""

    slug: str
    name: str
    role: str
    description: str
    capabilities: list[str] = field(default_factory=list)
    permission_boundaries: list[str] = field(default_factory=list)
    default_temperature: float = 0.3
    default_max_tokens: int = 2048


class AgentInputBase(BaseModel):
    """Base Pydantic schema for validated agent inputs."""

    prompt: str = Field(min_length=1, max_length=100000)
    instructions: str | None = Field(default=None, max_length=16000)
    context: dict[str, Any] = Field(default_factory=dict)


AgentMessageType = Literal[
    "task_assignment",
    "task_acceptance",
    "task_progress",
    "result_delivery",
    "error_report",
    "clarification_request",
    "verification_feedback",
]


class AgentMessageEnvelope(BaseModel):
    """Standardized agent-to-agent communication protocol envelope."""

    message_id: str = Field(default_factory=lambda: str(uuid4()))
    request_id: str = Field(default_factory=lambda: str(uuid4()))
    correlation_id: str | None = None
    sender_agent: str = Field(min_length=2, max_length=64)
    receiver_agent: str = Field(min_length=2, max_length=64)
    task_id: str | None = None
    conversation_id: str | None = None
    user_id: str | None = None
    message_type: AgentMessageType
    payload: dict[str, Any] = Field(default_factory=dict)
    expected_output: str | None = None
    execution_status: str = "dispatched"
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    context_summary: dict[str, Any] = Field(default_factory=dict)
