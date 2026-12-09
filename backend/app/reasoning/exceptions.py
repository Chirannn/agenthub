"""Phase 7 exceptions for reasoning, evaluation, autonomy, and self-improvement."""

from fastapi import status

from app.core.exceptions import AgentHubError


class ReasoningError(AgentHubError):
    """Base exception for Advanced Reasoning Engine errors."""

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(
            message,
            code="REASONING_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details,
        )


class AmbiguousObjectiveError(ReasoningError):
    """Raised when essential task parameters are missing and clarification is required."""

    def __init__(self, message: str, *, missing_information: list[str]) -> None:
        super().__init__(
            message,
            details={"missing_information": missing_information},
        )
        self.missing_information = missing_information


class ReasoningBudgetError(ReasoningError):
    """Raised when reasoning, revision, or recovery exceeds configured iteration budgets."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = "REASONING_BUDGET_EXCEEDED"


class AutonomyPolicyError(AgentHubError):
    """Raised when an autonomy level transition or action violates security policy."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="AUTONOMY_POLICY_ERROR",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ImprovementSafetyError(AgentHubError):
    """Raised when a self-improvement operation violates self-modification boundaries."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="IMPROVEMENT_SAFETY_ERROR",
            status_code=status.HTTP_403_FORBIDDEN,
        )
