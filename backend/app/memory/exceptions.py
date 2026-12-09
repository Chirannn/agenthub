"""Typed exceptions for Phase 5 Memory and Context Intelligence."""

from fastapi import status

from app.core.exceptions import AgentHubError


class MemoryError(AgentHubError):
    """Base exception for memory subsystem errors."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "MEMORY_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code)


class MemoryPermissionError(MemoryError):
    """Raised on unauthorized or cross-user memory access."""

    def __init__(self, message: str = "Access denied for memory resource.") -> None:
        super().__init__(message, code="MEMORY_PERMISSION_DENIED", status_code=status.HTTP_403_FORBIDDEN)


class MemoryNotFoundError(MemoryError):
    """Raised when a memory or conversation record does not exist."""

    def __init__(self, message: str = "Memory record not found.") -> None:
        super().__init__(message, code="MEMORY_NOT_FOUND", status_code=status.HTTP_404_NOT_FOUND)


class MemoryValidationError(MemoryError):
    """Raised on invalid memory input or category."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="MEMORY_VALIDATION_ERROR",
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
        )


class MemorySecretRejectedError(MemoryError):
    """Raised when an attempt is made to persist API keys, passwords, or tokens as memory."""

    def __init__(self, message: str = "Credentials and secrets cannot be stored in memory.") -> None:
        super().__init__(message, code="MEMORY_SECRET_REJECTED", status_code=status.HTTP_400_BAD_REQUEST)


class EmbeddingUnavailableError(MemoryError):
    """Raised when an embedding provider is unconfigured or unreachable."""

    def __init__(self, message: str = "Embedding provider unavailable.") -> None:
        super().__init__(message, code="EMBEDDING_UNAVAILABLE", status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
