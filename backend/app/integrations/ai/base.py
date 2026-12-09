"""Abstract Cloud AI Provider contract, bounded retries, and SSE streaming helpers."""

from abc import ABC, abstractmethod
import asyncio
from collections.abc import AsyncIterator
import random
from time import perf_counter
from typing import Any

import httpx

from app.integrations.ai.exceptions import (
    ProviderAuthenticationError,
    ProviderInvalidRequestError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from app.integrations.ai.schemas import (
    AIMessage,
    AIRequest,
    AIResponse,
    AIStreamEvent,
    ProviderHealthState,
    ProviderModelInfo,
    ProviderStatus,
    TokenUsage,
)

__all__ = [
    "AIMessage",
    "AIProvider",
    "AIRequest",
    "AIResponse",
    "AIStreamEvent",
    "ProviderHealthState",
    "ProviderModelInfo",
    "ProviderStatus",
    "TokenUsage",
]


class AIProvider(ABC):
    """Abstract base class implemented by all Cloud AI provider adapters."""

    slug: str
    name: str

    def __init__(
        self,
        *,
        api_key: str,
        default_model: str,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        self._api_key = api_key.strip()
        self.default_model = default_model.strip()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    @property
    def is_configured(self) -> bool:
        """True if an API key is supplied via environment configuration."""
        return bool(self._api_key)

    @property
    def has_model(self) -> bool:
        """True if a default model identifier is configured."""
        return bool(self.default_model)

    def _sanitize_text(self, text: str) -> str:
        """Ensure the provider's API key never appears in logs or error payloads."""
        if self._api_key and self._api_key in text:
            return text.replace(self._api_key, "[REDACTED]")
        return text

    def _classify_http_error(self, status_code: int, headers: httpx.Headers | dict[str, str] | None = None) -> Exception:
        """Map upstream HTTP status codes to typed, sanitized provider exceptions."""
        if status_code in (401, 403):
            return ProviderAuthenticationError(
                f"{self.name} authentication failed (HTTP {status_code}). Check API key permissions.",
                provider=self.slug,
            )
        if status_code == 429:
            retry_after_raw = headers.get("Retry-After") if headers else None
            retry_after: float | None = None
            if retry_after_raw:
                try:
                    retry_after = min(float(retry_after_raw), 10.0)
                except ValueError:
                    retry_after = None
            return ProviderRateLimitError(
                f"{self.name} rate limit exceeded (HTTP 429).",
                provider=self.slug,
                retry_after_seconds=retry_after,
            )
        if status_code >= 500:
            return ProviderUnavailableError(
                f"{self.name} service unavailable (HTTP {status_code}).",
                provider=self.slug,
            )
        return ProviderInvalidRequestError(
            f"{self.name} rejected request (HTTP {status_code}).",
            provider=self.slug,
        )

    def configuration_status(self) -> ProviderStatus:
        """Return safe configuration status without making a remote API call."""
        if not self.is_configured:
            return ProviderStatus(
                slug=self.slug,
                name=self.name,
                configured=False,
                model_configured=self.has_model,
                active_model=self.default_model or None,
                health=ProviderHealthState.UNCONFIGURED,
                detail=f"{self.name} API key is not configured.",
            )
        if not self.has_model:
            return ProviderStatus(
                slug=self.slug,
                name=self.name,
                configured=True,
                model_configured=False,
                active_model=None,
                health=ProviderHealthState.CONFIGURED,
                detail=f"{self.name} API key is configured; select or configure a model identifier.",
            )
        return ProviderStatus(
            slug=self.slug,
            name=self.name,
            configured=True,
            model_configured=True,
            active_model=self.default_model,
            health=ProviderHealthState.CONFIGURED,
            detail=f"{self.name} credentials and model are configured (validation pending).",
        )

    async def _request_with_retries(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], float]:
        """Execute an HTTP request with bounded exponential backoff on retryable errors."""
        last_exc: Exception | None = None
        started = perf_counter()

        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    response = await client.request(
                        method,
                        url,
                        headers=headers,
                        params=params,
                        json=json_body,
                    )
                if response.status_code >= 400:
                    classified = self._classify_http_error(response.status_code, response.headers)
                    if getattr(classified, "retryable", False) and attempt < self.max_retries:
                        wait = getattr(classified, "retry_after_seconds", None) or (0.5 * (2**attempt) + random.uniform(0.05, 0.35))
                        await asyncio.sleep(min(float(wait), 5.0))
                        last_exc = classified
                        continue
                    raise classified

                latency_ms = round((perf_counter() - started) * 1000, 2)
                return response.json(), latency_ms
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = ProviderUnavailableError(
                    self._sanitize_text(f"{self.name} request failed: {exc}"),
                    provider=self.slug,
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt) + random.uniform(0.05, 0.35))
                    continue
                raise last_exc from exc

        if last_exc is not None:
            raise last_exc
        raise ProviderUnavailableError(
            f"{self.name} request failed after bounded retries.",
            provider=self.slug,
        )

    @abstractmethod
    async def validate_connection(self) -> ProviderStatus:
        """Actively verify connectivity and authentication against the provider API."""

    @abstractmethod
    async def list_models(self) -> list[ProviderModelInfo]:
        """Retrieve available models from the provider API (or configured defaults)."""

    @abstractmethod
    async def generate(self, request: AIRequest) -> AIResponse:
        """Execute a non-streaming text/chat completion request using the provider."""

    @abstractmethod
    def stream(self, request: AIRequest) -> AsyncIterator[AIStreamEvent]:
        """Execute a streaming completion yielding normalized AIStreamEvent chunks."""
