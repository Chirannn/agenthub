"""Typed exceptions for the Phase 4 LangGraph Multi-Agent Orchestration Engine."""

from fastapi import status

from app.core.exceptions import AgentHubError


class OrchestrationError(AgentHubError):
    """Base exception for multi-agent workflow orchestration errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ORCHESTRATION_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        details: dict | None = None,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code, details=details)


class TaskNotFoundError(OrchestrationError):
    """Raised when a requested workflow task does not exist."""

    def __init__(self, task_id: str) -> None:
        super().__init__(
            f"Task '{task_id}' not found.",
            code="TASK_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class TaskPermissionError(OrchestrationError):
    """Raised when a user attempts to inspect or control another user's task."""

    def __init__(self, message: str = "Access denied for this task.") -> None:
        super().__init__(
            message,
            code="TASK_PERMISSION_DENIED",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class TaskControlError(OrchestrationError):
    """Raised when an invalid lifecycle transition is requested (e.g., resuming a completed task)."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="TASK_CONTROL_ERROR",
            status_code=status.HTTP_409_CONFLICT,
        )


class PlanValidationError(OrchestrationError):
    """Raised when a Planner execution plan contains cycles, missing dependencies, or invalid agents."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="PLAN_VALIDATION_ERROR",
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
        )


class WorkflowLoopError(OrchestrationError):
    """Raised when workflow iterations or retries exceed safety bounds."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="WORKFLOW_LOOP_EXCEEDED",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
