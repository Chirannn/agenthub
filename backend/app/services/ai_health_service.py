"""Provider health monitoring and last-known connectivity state tracker."""

import asyncio
from datetime import datetime, timezone
from time import monotonic
from typing import Any

from app.integrations.ai.base import ProviderHealthState, ProviderStatus
from app.integrations.ai.registry import AIProviderRegistry, get_provider_registry
from app.services.ai_config_service import ai_config_service


class AIHealthService:
    """Tracks live provider health, latency, auth failures, rate limits, and last success."""

    def __init__(self) -> None:
        self._last_checked: dict[str, ProviderStatus] = {}
        self._last_success_at: dict[str, str] = {}
        self._auth_failures: dict[str, int] = {}
        self._rate_limits: dict[str, int] = {}
        self._consecutive_failures: dict[str, int] = {}
        self._circuit_open_until: dict[str, float] = {}

    def reset(self) -> None:
        """Clear cached health telemetry (used in tests)."""
        self._last_checked.clear()
        self._last_success_at.clear()
        self._auth_failures.clear()
        self._rate_limits.clear()
        self._consecutive_failures.clear()
        self._circuit_open_until.clear()

    def is_circuit_open(self, provider_slug: str) -> bool:
        """True when a provider has tripped the consecutive-failure circuit breaker."""
        until = self._circuit_open_until.get(provider_slug, 0.0)
        if until <= 0.0:
            return False
        if monotonic() >= until:
            # Half-open recovery: allow next probe/request
            self._circuit_open_until.pop(provider_slug, None)
            return False
        return True

    def record_success(self, provider_slug: str, *, latency_ms: float | None = None, model: str | None = None) -> None:
        """Record a successful API call for a provider and close its circuit."""
        now = datetime.now(timezone.utc).isoformat()
        self._last_success_at[provider_slug] = now
        self._consecutive_failures[provider_slug] = 0
        self._circuit_open_until.pop(provider_slug, None)
        existing = self._last_checked.get(provider_slug)
        if existing is not None:
            existing.health = ProviderHealthState.CONNECTED
            existing.latency_ms = latency_ms
            existing.last_success_at = now
            existing.checked_at = now
            if model:
                existing.active_model = model

    def record_failure(self, provider_slug: str, *, state: ProviderHealthState, detail: str) -> None:
        """Record an authentication, rate-limit, or availability failure."""
        now = datetime.now(timezone.utc).isoformat()
        if state == ProviderHealthState.AUTH_FAILED:
            self._auth_failures[provider_slug] = self._auth_failures.get(provider_slug, 0) + 1
        elif state == ProviderHealthState.RATE_LIMITED:
            self._rate_limits[provider_slug] = self._rate_limits.get(provider_slug, 0) + 1

        failures = self._consecutive_failures.get(provider_slug, 0) + 1
        self._consecutive_failures[provider_slug] = failures
        if failures >= 3:
            self._circuit_open_until[provider_slug] = monotonic() + 30.0

        existing = self._last_checked.get(provider_slug)
        if existing is not None:
            existing.health = state
            existing.detail = detail
            existing.checked_at = now

    async def check_provider(
        self,
        slug: str,
        *,
        registry: AIProviderRegistry | None = None,
    ) -> ProviderStatus | None:
        """Actively probe a single Cloud AI provider and cache its verified state."""
        reg = registry or get_provider_registry()
        provider = reg.get(slug)
        if provider is None:
            return None

        configured_model = ai_config_service.get_model_for_provider(slug)
        if configured_model:
            provider.default_model = configured_model

        status = await provider.validate_connection()
        if status.health == ProviderHealthState.CONNECTED:
            now = datetime.now(timezone.utc).isoformat()
            self._last_success_at[slug] = now
            status.last_success_at = now
        else:
            status.last_success_at = self._last_success_at.get(slug)
            if status.health == ProviderHealthState.AUTH_FAILED:
                self._auth_failures[slug] = self._auth_failures.get(slug, 0) + 1
            elif status.health == ProviderHealthState.RATE_LIMITED:
                self._rate_limits[slug] = self._rate_limits.get(slug, 0) + 1

        self._last_checked[slug] = status
        return status

    async def check_all(self, *, registry: AIProviderRegistry | None = None) -> list[ProviderStatus]:
        """Actively probe all registered providers concurrently."""
        reg = registry or get_provider_registry()
        tasks = [self.check_provider(p.slug, registry=reg) for p in reg.list_providers()]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r is not None]

    def get_snapshot(self, *, registry: AIProviderRegistry | None = None) -> list[dict[str, Any]]:
        """Return latest known status for all providers without fabricating connectivity."""
        reg = registry or get_provider_registry()
        cfg = ai_config_service.get_runtime_config()
        snapshot: list[dict[str, Any]] = []

        for provider in reg.list_providers():
            configured_model = ai_config_service.get_model_for_provider(provider.slug)
            if configured_model:
                provider.default_model = configured_model

            cached = self._last_checked.get(provider.slug)
            status = cached if (cached and provider.is_configured) else provider.configuration_status()
            if not provider.is_configured:
                status = provider.configuration_status()

            snapshot.append(
                {
                    "slug": status.slug,
                    "name": status.name,
                    "configured": status.configured,
                    "model_configured": bool(configured_model),
                    "active_model": configured_model,
                    "health": status.health.value,
                    "available": status.health == ProviderHealthState.CONNECTED,
                    "detail": status.detail,
                    "latency_ms": status.latency_ms,
                    "last_success_at": self._last_success_at.get(provider.slug) or status.last_success_at,
                    "checked_at": status.checked_at,
                    "auth_failures": self._auth_failures.get(provider.slug, 0),
                    "rate_limit_hits": self._rate_limits.get(provider.slug, 0),
                    "is_default": provider.slug == cfg.default_provider,
                    "is_fallback": provider.slug == cfg.fallback_provider,
                    "is_approved": provider.slug in cfg.approved_providers,
                }
            )
        return snapshot


ai_health_service = AIHealthService()
