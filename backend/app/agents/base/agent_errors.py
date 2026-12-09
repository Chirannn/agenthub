"""Typed exception hierarchy for agent validation, permissions, loops, and execution."""

from fastapi import status

from app.core.exceptions import AgentHubError


class AgentError(AgentHubError):
    """Base exception for agent execution and lifecycle failures."""

    def __init__(
        self,
        message: str,
        *,
        agent_slug: str,
        code: str = "AGENT_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: dict | None = None,
    ) -> None:
        merged = {"agent_slug": agent_slug, **(details or {})}
        super().__init__(message, code=code, status_code=status_code, details=merged)
        self.agent_slug = agent_slug


class AgentValidationError(AgentError):
    """Raised when agent input or structured LLM output fails schema validation."""

    def __init__(self, message: str, *, agent_slug: str, details: dict | None = None) -> None:
        super().__init__(
            message,
            agent_slug=agent_slug,
            code="AGENT_VALIDATION_ERROR",
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            details=details,
        )


class AgentPermissionError(AgentError):
    """Raised when an agent lacks authorization for a user, memory, or tool action."""

    def __init__(self, message: str, *, agent_slug: str) -> None:
        super().__init__(
            message,
            agent_slug=agent_slug,
            code="AGENT_PERMISSION_ERROR",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class AgentDisabledError(AgentError):
    """Raised when attempting to execute an agent that is currently disabled."""

    def __init__(self, agent_slug: str) -> None:
        super().__init__(
            f"Agent '{agent_slug}' is currently disabled.",
            agent_slug=agent_slug,
            code="AGENT_DISABLED",
            status_code=status.HTTP_409_CONFLICT,
        )


class AgentTimeoutError(AgentError):
    """Raised when an agent execution exceeds its configured timeout budget."""

    def __init__(self, agent_slug: str, timeout_seconds: float) -> None:
        super().__init__(
            f"Agent '{agent_slug}' timed out after {timeout_seconds}s.",
            agent_slug=agent_slug,
            code="AGENT_TIMEOUT",
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
        )


class AgentCancelledError(AgentError):
    """Raised when an agent execution is cancelled."""

    def __init__(self, agent_slug: str) -> None:
        super().__init__(
            f"Agent '{agent_slug}' execution was cancelled.",
            agent_slug=agent_slug,
            code="AGENT_CANCELLED",
            status_code=status.HTTP_499_CLIENT_CLOSED_REQUEST if hasattr(status, "HTTP_499_CLIENT_CLOSED_REQUEST") else 499,
        )


class AgentLoopError(AgentError):
    """Raised when a circular or overly deep agent-to-agent delegation is detected."""

    def __init__(self, message: str, *, agent_slug: str) -> None:
        super().__init__(
            message,
            agent_slug=agent_slug,
            code="AGENT_DELEGATION_LOOP",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class AgentExecutionError(AgentError):
    """Raised on unrecoverable processing failures inside an agent."""

    def __init__(self, message: str, *, agent_slug: str, details: dict | None = None) -> None:
        super().__init__(
            message,
            agent_slug=agent_slug,
            code="AGENT_EXECUTION_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details=details,
        )
