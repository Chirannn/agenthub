"""Pydantic v2 API schemas for the Agent Registry, configuration, and execution."""

from typing import Any

from pydantic import BaseModel, Field


class AgentSummarySchema(BaseModel):
    """Metadata, model assignment, and lifecycle state for a registered agent."""

    slug: str
    name: str
    role: str
    description: str
    capabilities: list[str]
    permission_boundaries: list[str]
    enabled: bool
    status: str
    assigned_provider: str | None = None
    assigned_model: str | None = None
    temperature: float
    max_tokens: int
    last_execution_at: str | None = None
    last_error: str | None = None
    system_prompt_preview: str = ""


class AgentStatusSchema(BaseModel):
    """Status snapshot for a single agent."""

    slug: str
    enabled: bool
    status: str
    assigned_provider: str | None = None
    assigned_model: str | None = None
    last_execution_at: str | None = None
    last_error: str | None = None


class AgentCapabilitiesSchema(BaseModel):
    """Capabilities, permissions, and schema metadata for a single agent."""

    slug: str
    name: str
    role: str
    capabilities: list[str]
    permission_boundaries: list[str]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None


class AgentConfigUpdateRequest(BaseModel):
    """Authorized request to update agent enablement, model assignment, or parameters."""

    enabled: bool | None = None
    provider: str | None = Field(default=None, min_length=2, max_length=64)
    model: str | None = Field(default=None, max_length=128)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=32768)


class AgentPermissionsInput(BaseModel):
    """Optional explicit permissions requested for an agent execution."""

    allow_web_search: bool = True
    allow_sandbox_exec: bool = False
    allow_memory_read: bool = True
    allow_memory_write: bool = False
    allow_external_tools: bool = False
    approved_tools: list[str] = Field(default_factory=list)


class AgentExecuteRequest(BaseModel):
    """Payload to invoke a specific specialized agent."""

    payload: dict[str, Any]
    task_id: str | None = None
    conversation_id: str | None = None
    timeout_seconds: float = Field(default=45.0, ge=1.0, le=120.0)
    permissions: AgentPermissionsInput = Field(default_factory=AgentPermissionsInput)


class AgentExecutionResponse(BaseModel):
    """Standardized agent execution result returned over REST."""

    execution_id: str
    agent_slug: str
    status: str
    output: dict[str, Any]
    raw_text: str = ""
    provider: str | None = None
    model: str | None = None
    usage: dict[str, int]
    duration_ms: float
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)
    started_at: str
    completed_at: str
