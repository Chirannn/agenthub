"""Phase 6 tool ecosystem and integration exception hierarchy."""

from typing import Any

from fastapi import status

from app.core.exceptions import AgentHubError


class ToolError(AgentHubError):
    """Base exception for all Phase 6 tool ecosystem failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "TOOL_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        tool_name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        merged = dict(details or {})
        if tool_name:
            merged.setdefault("tool_name", tool_name)
        super().__init__(message, code=code, status_code=status_code, details=merged)
        self.tool_name = tool_name


class ToolNotFoundError(ToolError):
    """Raised when a requested tool or MCP server is not registered."""

    def __init__(self, tool_name: str, message: str | None = None) -> None:
        super().__init__(
            message or f"Tool '{tool_name}' is not registered.",
            code="TOOL_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
            tool_name=tool_name,
        )


class ToolValidationError(ToolError):
    """Raised when tool arguments, schemas, or paths fail strict validation."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            code="TOOL_VALIDATION_ERROR",
            status_code=422,
            tool_name=tool_name,
            details=details,
        )


class ToolPermissionError(ToolError):
    """Raised when the caller lacks permission or policy authorization for a tool."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            code="TOOL_PERMISSION_DENIED",
            status_code=status.HTTP_403_FORBIDDEN,
            tool_name=tool_name,
            details=details,
        )


class ToolApprovalRequiredError(ToolError):
    """Raised when a consequential tool action requires explicit user approval."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        approval_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        merged = dict(details or {})
        if approval_id:
            merged["approval_id"] = approval_id
        super().__init__(
            message,
            code="TOOL_APPROVAL_REQUIRED",
            status_code=status.HTTP_409_CONFLICT,
            tool_name=tool_name,
            details=merged,
        )
        self.approval_id = approval_id


class ToolTimeoutError(ToolError):
    """Raised when a tool execution exceeds its timeout budget."""

    def __init__(self, tool_name: str, timeout_seconds: float) -> None:
        super().__init__(
            f"Tool '{tool_name}' timed out after {timeout_seconds}s.",
            code="TOOL_TIMEOUT",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            tool_name=tool_name,
            details={"timeout_seconds": timeout_seconds},
        )


class ToolRateLimitError(ToolError):
    """Raised when per-tool or per-user invocation rate limits are exceeded."""

    def __init__(self, tool_name: str, retry_after_seconds: float = 60.0) -> None:
        super().__init__(
            f"Rate limit exceeded for tool '{tool_name}'. Retry after {retry_after_seconds:.1f}s.",
            code="TOOL_RATE_LIMITED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            tool_name=tool_name,
            details={"retry_after_seconds": retry_after_seconds},
        )


class ToolCircuitOpenError(ToolError):
    """Raised when repeated failures have opened a tool circuit breaker."""

    def __init__(self, tool_name: str, reset_in_seconds: float) -> None:
        super().__init__(
            f"Circuit breaker open for tool '{tool_name}'. Try again in {reset_in_seconds:.1f}s.",
            code="TOOL_CIRCUIT_OPEN",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            tool_name=tool_name,
            details={"reset_in_seconds": reset_in_seconds},
        )


class ToolExecutionError(ToolError):
    """Raised when a tool fails during execution after validation."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message,
            code="TOOL_EXECUTION_FAILED",
            status_code=status.HTTP_502_BAD_GATEWAY,
            tool_name=tool_name,
            details=details,
        )


class IntegrationConnectionError(ToolError):
    """Raised when an external integration lacks valid credentials or connection."""

    def __init__(
        self,
        integration_name: str,
        message: str | None = None,
    ) -> None:
        super().__init__(
            message or f"Integration '{integration_name}' is not connected or lacks valid credentials.",
            code="INTEGRATION_NOT_CONNECTED",
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            details={"integration": integration_name},
        )
        self.integration_name = integration_name


class MCPError(ToolError):
    """Raised when an MCP server registration, discovery, or invocation fails."""

    def __init__(
        self,
        message: str,
        *,
        server_name: str | None = None,
        status_code: int = status.HTTP_502_BAD_GATEWAY,
    ) -> None:
        super().__init__(
            message,
            code="MCP_ERROR",
            status_code=status_code,
            details={"server_name": server_name} if server_name else None,
        )
        self.server_name = server_name
