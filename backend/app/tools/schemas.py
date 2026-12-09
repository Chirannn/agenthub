"""Pydantic schemas for tools, executions, approvals, integrations, and MCP."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

ToolCategory = Literal[
    "web_search",
    "browser",
    "filesystem",
    "documents",
    "code",
    "productivity",
    "developer",
    "custom",
    "mcp",
    "data",
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ToolDescriptor(BaseModel):
    """Structured metadata and safety contract for a registered tool."""

    name: str
    category: ToolCategory
    description: str
    capabilities: list[str] = Field(default_factory=list)
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    required_permissions: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    is_enabled: bool = True
    is_external: bool = False
    is_idempotent: bool = True
    integration_name: str | None = None
    version: str = "1.0.0"
    health_status: Literal["healthy", "degraded", "unavailable"] = "healthy"
    timeout_seconds: float = 15.0
    rate_limit_per_minute: int = 30
    consequential_actions: list[str] = Field(default_factory=list)


class ToolExecutionRequest(BaseModel):
    """Direct API / service request to execute a registered tool."""

    tool_name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    task_id: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)
    approved: bool = False
    approval_id: str | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.1, le=120.0)


class ToolExecutionResult(BaseModel):
    """Normalized execution response returned by ToolExecutor & ToolManager."""

    execution_id: str = Field(default_factory=lambda: str(uuid4()))
    tool_name: str
    category: str
    status: Literal["success", "failed", "approval_required", "blocked"]
    output: dict[str, Any] = Field(default_factory=dict)
    normalized_summary: str = ""
    duration_ms: float = 0.0
    idempotency_key: str | None = None
    replayed_idempotent: bool = False
    approval_id: str | None = None
    error_message: str | None = None
    untrusted_external_data: bool = False
    timestamp: str = Field(default_factory=_utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolToggleRequest(BaseModel):
    """Admin request to enable or disable a registered tool."""

    is_enabled: bool


class ToolApprovalItem(BaseModel):
    """Pending or resolved approval request for a consequential tool action."""

    approval_id: str = Field(default_factory=lambda: str(uuid4()))
    tool_name: str
    category: str
    user_id: str | None = None
    task_id: str | None = None
    reason: str
    arguments_preview: dict[str, Any] = Field(default_factory=dict)
    status: Literal["pending", "approved", "rejected"] = "pending"
    decided_by: str | None = None
    comment: str | None = None
    created_at: str = Field(default_factory=_utc_now)
    decided_at: str | None = None


class ApprovalDecisionRequest(BaseModel):
    """User or admin decision on a pending tool approval request."""

    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=500)


class IntegrationConnectionInfo(BaseModel):
    """Secret-redacted status summary for an external integration."""

    integration_name: str
    display_name: str
    category: str
    auth_type: Literal["oauth2", "api_key", "local_sandbox", "none"]
    connected: bool
    status: Literal["connected", "disconnected", "configured_env", "expired", "error"]
    account_label: str | None = None
    scopes: list[str] = Field(default_factory=list)
    token_hint: str | None = None
    expires_at: str | None = None
    updated_at: str | None = None
    requires_env_or_user_auth: bool = False


class ConnectIntegrationRequest(BaseModel):
    """Payload for connecting an external integration via OAuth2 token or API key."""

    auth_type: Literal["oauth2", "api_key"] = "api_key"
    token: str = Field(min_length=4, max_length=4096)
    refresh_token: str | None = Field(default=None, max_length=4096)
    account_label: str | None = Field(default=None, max_length=128)
    scopes: list[str] = Field(default_factory=list)
    expires_in_seconds: int | None = Field(default=None, ge=60, le=31_536_000)


class MCPServerRegistrationRequest(BaseModel):
    """Register or update a trusted MCP server over HTTP/SSE or validated local config."""

    server_name: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    transport: Literal["http", "sse"] = "http"
    endpoint_url: str = Field(min_length=8, max_length=512)
    description: str = Field(default="", max_length=300)
    auth_token: str | None = Field(default=None, max_length=2048)
    trusted: bool = True
    requires_approval: bool = True
    timeout_seconds: float = Field(default=10.0, gt=0.5, le=60.0)


class MCPServerDescriptor(BaseModel):
    """Public metadata for a registered MCP server (secrets stripped)."""

    server_name: str
    transport: str
    endpoint_url: str
    description: str = ""
    trusted: bool = True
    requires_approval: bool = True
    is_enabled: bool = True
    health_status: Literal["healthy", "degraded", "unreachable", "unknown"] = "unknown"
    discovered_tools: list[str] = Field(default_factory=list)
    last_checked_at: str | None = None
    last_error: str | None = None


class ToolCapabilityMatch(BaseModel):
    """Scored candidate returned by capability matching for ToolAgent/Orchestrator."""

    tool_name: str
    category: str
    score: float
    reason: str
    requires_approval: bool
    missing_permissions: list[str] = Field(default_factory=list)
    missing_integration: str | None = None
    is_ready: bool = True
