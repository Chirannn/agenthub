"""Typed Cloud AI provider exceptions for controlled retry and fallback handling."""

from fastapi import status

from app.core.exceptions import AIProviderError


class ProviderConfigurationError(AIProviderError):
    """Raised when a provider lacks required API credentials or model settings."""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(
            message,
            provider=provider,
            status_code=status.HTTP_400_BAD_REQUEST,
            retryable=False,
        )
        self.code = "PROVIDER_NOT_CONFIGURED"


class ProviderAuthenticationError(AIProviderError):
    """Raised on HTTP 401/403 authentication or authorization failures (never retried)."""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(
            message,
            provider=provider,
            status_code=status.HTTP_502_BAD_GATEWAY,
            retryable=False,
        )
        self.code = "PROVIDER_AUTH_FAILED"


class ProviderRateLimitError(AIProviderError):
    """Raised on HTTP 429 rate-limit responses from an upstream provider."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            retryable=True,
        )
        self.code = "PROVIDER_RATE_LIMITED"
        self.retry_after_seconds = retry_after_seconds


class ProviderUnavailableError(AIProviderError):
    """Raised on transient upstream 5xx, timeout, or network transport failures."""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(
            message,
            provider=provider,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
        self.code = "PROVIDER_UNAVAILABLE"


class ProviderInvalidRequestError(AIProviderError):
    """Raised on non-retryable 4xx payload or invalid model errors."""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(
            message,
            provider=provider,
            status_code=status.HTTP_400_BAD_REQUEST,
            retryable=False,
        )
        self.code = "PROVIDER_INVALID_REQUEST"


class AllProvidersFailedError(AIProviderError):
    """Raised when both primary and any approved fallback providers fail."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        attempts: list[dict] | None = None,
        diagnostics: dict | None = None,
    ) -> None:
        super().__init__(
            message,
            provider=provider,
            status_code=status.HTTP_502_BAD_GATEWAY,
            retryable=False,
        )
        self.code = "ALL_PROVIDERS_FAILED"
        self.attempts = attempts or []
        self.diagnostics = diagnostics or {}
