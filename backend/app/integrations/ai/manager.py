"""Central AI Model Manager coordinating routing, streaming, fallback, and metering."""

from collections.abc import AsyncIterator
from dataclasses import replace
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.integrations.ai.base import (
    AIProvider,
    AIRequest,
    AIResponse,
    AIStreamEvent,
    ProviderHealthState,
    ProviderModelInfo,
    TokenUsage,
)
from app.integrations.ai.exceptions import (
    AllProvidersFailedError,
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderInvalidRequestError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from app.integrations.ai.model_registry import model_capability_registry
from app.integrations.ai.model_router import IntelligentModelRouter, intelligent_model_router
from app.integrations.ai.registry import AIProviderRegistry, get_provider_registry
from app.services.ai_config_service import AIConfigService, ai_config_service
from app.services.ai_health_service import AIHealthService, ai_health_service
from app.services.ai_usage_service import AIUsageService, ai_usage_service

logger = get_logger("agenthub.ai.manager")


class AIModelManager:
    """Unified interface for all agent and API interactions with Cloud AI providers."""

    def __init__(
        self,
        *,
        registry: AIProviderRegistry | None = None,
        config_service: AIConfigService | None = None,
        usage_service: AIUsageService | None = None,
        health_service: AIHealthService | None = None,
    ) -> None:
        self.registry = registry or get_provider_registry()
        self.config_service = config_service or ai_config_service
        self.usage_service = usage_service or ai_usage_service
        self.health_service = health_service or ai_health_service

    def _resolve_target(self, request: AIRequest) -> tuple[str, str | None, float, int]:
        """Resolve provider, model, temperature, and max_tokens for a request."""
        cfg = self.config_service.get_runtime_config()

        provider_slug = (request.provider or "").lower().strip()
        model_id = request.model.strip() if request.model else None
        temperature = request.temperature
        max_tokens = request.max_tokens

        if not provider_slug and request.agent_slug:
            binding = cfg.agent_assignments.get(request.agent_slug)
            if binding:
                provider_slug = str(binding.get("provider") or cfg.default_provider).lower()
                if not model_id and binding.get("model"):
                    model_id = str(binding["model"])
                if binding.get("temperature") is not None:
                    temperature = float(binding["temperature"])
                if binding.get("max_tokens") is not None:
                    max_tokens = int(binding["max_tokens"])

        if not provider_slug:
            provider_slug = cfg.default_provider

        if provider_slug not in cfg.approved_providers:
            raise ProviderConfigurationError(
                f"Provider '{provider_slug}' is not approved in current routing policy.",
                provider=provider_slug,
            )

        if not model_id:
            model_id = self.config_service.get_model_for_provider(provider_slug)

        # Capability-aware check: if images or specific capabilities are required, verify/route via IntelligentModelRouter
        if request.has_images or request.required_capabilities or request.task_category:
            router = IntelligentModelRouter(
                capability_registry=model_capability_registry,
                config_service=self.config_service,
            )
            selection = router.select_model(
                request,
                provider_registry=self.registry,
                preferred_provider=provider_slug or None,
                preferred_model=model_id,
                require_configured=False,
            )
            return selection.provider_slug, selection.model_id, temperature, max_tokens

        return provider_slug, model_id, temperature, max_tokens

    def _resolve_fallback_provider(self, primary_slug: str, request: AIRequest) -> tuple[AIProvider, str | None] | None:
        """Return an approved, configured, capability-compatible fallback provider if permitted."""
        router = IntelligentModelRouter(
            capability_registry=model_capability_registry,
            config_service=self.config_service,
        )
        return router.select_compatible_fallback(
            primary_slug,
            request,
            provider_registry=self.registry,
        )

    @staticmethod
    def _is_fallback_eligible(exc: Exception) -> bool:
        """Only retryable infrastructure/rate-limit errors trigger fallback—never auth or bad requests."""
        return isinstance(exc, (ProviderRateLimitError, ProviderUnavailableError))

    @staticmethod
    def _health_state_for_error(exc: Exception) -> ProviderHealthState:
        if isinstance(exc, ProviderAuthenticationError):
            return ProviderHealthState.AUTH_FAILED
        if isinstance(exc, ProviderRateLimitError):
            return ProviderHealthState.RATE_LIMITED
        if isinstance(exc, ProviderUnavailableError):
            return ProviderHealthState.UNAVAILABLE
        return ProviderHealthState.ERROR

    async def list_available_models(self, *, probe: bool = False) -> list[ProviderModelInfo]:
        """List models across all approved providers (live query when probe=True)."""
        cfg = self.config_service.get_runtime_config()
        models: list[ProviderModelInfo] = []
        for slug in cfg.approved_providers:
            provider = self.registry.get(slug)
            if provider is None:
                continue
            configured_model = self.config_service.get_model_for_provider(slug)
            if configured_model:
                provider.default_model = configured_model

            if probe and provider.is_configured:
                try:
                    models.extend(await provider.list_models())
                    continue
                except Exception as exc:
                    logger.warning("Model discovery probe failed for %s: %s", slug, exc)

            if configured_model:
                prof = model_capability_registry.infer_fallback_profile(slug, configured_model)
                models.append(prof.to_provider_model_info(source="configured", available=provider.is_configured))
            else:
                for prof in model_capability_registry.list_profiles(provider=slug):
                    models.append(prof.to_provider_model_info(source="registry", available=provider.is_configured))
        return models

    async def generate(
        self,
        request: AIRequest,
        *,
        session: AsyncSession | None = None,
        user_id: UUID | None = None,
    ) -> AIResponse:
        """Execute a standardized generation request with bounded retry, circuit breaker & fallback."""
        request_id = str(uuid4())
        primary_slug, primary_model, temperature, max_tokens = self._resolve_target(request)
        primary_provider = self.registry.get(primary_slug)
        if primary_provider is None:
            raise ProviderConfigurationError(f"Unknown provider '{primary_slug}'.", provider=primary_slug)

        if self.health_service.is_circuit_open(primary_slug):
            fb_for_open = self._resolve_fallback_provider(primary_slug, request)
            if fb_for_open is not None and not self.health_service.is_circuit_open(fb_for_open[0].slug):
                logger.info(
                    "Circuit open for primary provider '%s' (request_id=%s); routing directly to '%s'.",
                    primary_slug,
                    request_id,
                    fb_for_open[0].slug,
                )
                primary_provider, primary_model = fb_for_open
                primary_slug = primary_provider.slug

        resolved_req = replace(
            request,
            provider=primary_slug,
            model=primary_model or primary_provider.default_model,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        started = perf_counter()
        try:
            response = await primary_provider.generate(resolved_req)
            cost = self.config_service.estimate_cost_usd(
                response.model,
                response.usage.prompt_tokens,
                response.usage.completion_tokens,
            )
            response.estimated_cost_usd = cost
            response.raw_metadata = {
                **(response.raw_metadata or {}),
                "request_id": request_id,
                "provider_used": primary_slug,
                "fallback_used": False,
            }
            self.health_service.record_success(
                primary_slug,
                latency_ms=response.latency_ms,
                model=response.model,
            )
            await self.usage_service.record(
                provider_slug=primary_slug,
                model_identifier=response.model,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
                duration_ms=response.latency_ms,
                success=True,
                fallback_used=False,
                estimated_cost_usd=cost,
                request_type="generate",
                agent_slug=request.agent_slug,
                user_id=user_id,
                session=session,
            )
            return response
        except Exception as primary_exc:
            primary_duration = round((perf_counter() - started) * 1000, 2)
            self.health_service.record_failure(
                primary_slug,
                state=self._health_state_for_error(primary_exc),
                detail=str(primary_exc),
            )
            await self.usage_service.record(
                provider_slug=primary_slug,
                model_identifier=resolved_req.model or "unset",
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                duration_ms=primary_duration,
                success=False,
                fallback_used=False,
                error_message=str(primary_exc),
                request_type="generate",
                agent_slug=request.agent_slug,
                user_id=user_id,
                session=session,
            )

            if not self._is_fallback_eligible(primary_exc):
                raise

            fallback_target = self._resolve_fallback_provider(primary_slug, request)
            if fallback_target is None:
                raise

            fb_provider, fb_model = fallback_target
            logger.warning(
                "Falling back from %s to %s due to retryable error: %s",
                primary_slug,
                fb_provider.slug,
                primary_exc,
            )
            fb_req = replace(resolved_req, provider=fb_provider.slug, model=fb_model)
            fb_started = perf_counter()
            try:
                fb_response = await fb_provider.generate(fb_req)
                fb_cost = self.config_service.estimate_cost_usd(
                    fb_response.model,
                    fb_response.usage.prompt_tokens,
                    fb_response.usage.completion_tokens,
                )
                fb_response.fallback_used = True
                fb_response.original_provider = primary_slug
                fb_response.fallback_reason = str(primary_exc)
                fb_response.estimated_cost_usd = fb_cost
                fb_response.raw_metadata = {
                    **(fb_response.raw_metadata or {}),
                    "request_id": request_id,
                    "provider_used": fb_provider.slug,
                    "fallback_used": True,
                }

                self.health_service.record_success(
                    fb_provider.slug,
                    latency_ms=fb_response.latency_ms,
                    model=fb_response.model,
                )
                await self.usage_service.record(
                    provider_slug=fb_provider.slug,
                    model_identifier=fb_response.model,
                    prompt_tokens=fb_response.usage.prompt_tokens,
                    completion_tokens=fb_response.usage.completion_tokens,
                    total_tokens=fb_response.usage.total_tokens,
                    duration_ms=fb_response.latency_ms,
                    success=True,
                    fallback_used=True,
                    fallback_from_provider=primary_slug,
                    estimated_cost_usd=fb_cost,
                    request_type="generate",
                    agent_slug=request.agent_slug,
                    user_id=user_id,
                    metadata={"fallback_reason": str(primary_exc)},
                    session=session,
                )
                return fb_response
            except Exception as fb_exc:
                fb_duration = round((perf_counter() - fb_started) * 1000, 2)
                self.health_service.record_failure(
                    fb_provider.slug,
                    state=self._health_state_for_error(fb_exc),
                    detail=str(fb_exc),
                )
                await self.usage_service.record(
                    provider_slug=fb_provider.slug,
                    model_identifier=fb_model or "unset",
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_tokens=0,
                    duration_ms=fb_duration,
                    success=False,
                    fallback_used=True,
                    fallback_from_provider=primary_slug,
                    error_message=str(fb_exc),
                    request_type="generate",
                    agent_slug=request.agent_slug,
                    user_id=user_id,
                    session=session,
                )
                primary_cat = self._health_state_for_error(primary_exc).value
                fb_cat = self._health_state_for_error(fb_exc).value
                raise AllProvidersFailedError(
                    f"Primary provider '{primary_slug}' and fallback '{fb_provider.slug}' both failed.",
                    provider=primary_slug,
                    attempts=[
                        {"provider": primary_slug, "error_category": primary_cat, "error": str(primary_exc)},
                        {"provider": fb_provider.slug, "error_category": fb_cat, "error": str(fb_exc)},
                    ],
                    diagnostics={
                        "status": "failed",
                        "request_id": request_id,
                        "primary_provider": {"name": primary_slug, "status": "failed", "error_category": primary_cat},
                        "fallback_provider": {"name": fb_provider.slug, "status": "failed", "error_category": fb_cat},
                        "final_status": "failed",
                        "provider_used": None,
                    },
                ) from fb_exc

    async def stream(
        self,
        request: AIRequest,
        *,
        session: AsyncSession | None = None,
        user_id: UUID | None = None,
    ) -> AsyncIterator[AIStreamEvent]:
        """Stream incremental tokens with pre-stream controlled fallback and usage metering."""
        primary_slug, primary_model, temperature, max_tokens = self._resolve_target(request)
        primary_provider = self.registry.get(primary_slug)
        if primary_provider is None:
            raise ProviderConfigurationError(f"Unknown provider '{primary_slug}'.", provider=primary_slug)

        resolved_req = replace(
            request,
            provider=primary_slug,
            model=primary_model or primary_provider.default_model,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        yield AIStreamEvent(
            event="status",
            provider=primary_slug,
            model=resolved_req.model or "",
            metadata={"phase": "connecting"},
        )

        started = perf_counter()
        emitted_delta = False
        fallback_used = False
        original_provider: str | None = None
        fallback_reason: str | None = None
        active_provider = primary_provider
        active_req = resolved_req

        try:
            async for evt in active_provider.stream(active_req):
                if evt.event == "delta":
                    emitted_delta = True
                    yield evt
                elif evt.event == "done":
                    usage = evt.usage or TokenUsage()
                    cost = self.config_service.estimate_cost_usd(
                        evt.model,
                        usage.prompt_tokens,
                        usage.completion_tokens,
                    )
                    self.health_service.record_success(
                        active_provider.slug,
                        latency_ms=evt.latency_ms,
                        model=evt.model,
                    )
                    await self.usage_service.record(
                        provider_slug=active_provider.slug,
                        model_identifier=evt.model,
                        prompt_tokens=usage.prompt_tokens,
                        completion_tokens=usage.completion_tokens,
                        total_tokens=usage.total_tokens,
                        duration_ms=evt.latency_ms or round((perf_counter() - started) * 1000, 2),
                        success=True,
                        fallback_used=fallback_used,
                        fallback_from_provider=original_provider,
                        estimated_cost_usd=cost,
                        request_type="stream",
                        agent_slug=request.agent_slug,
                        user_id=user_id,
                        session=session,
                    )
                    evt.fallback_used = fallback_used
                    evt.original_provider = original_provider
                    evt.fallback_reason = fallback_reason
                    yield evt
            return
        except Exception as primary_exc:
            duration_ms = round((perf_counter() - started) * 1000, 2)
            self.health_service.record_failure(
                primary_slug,
                state=self._health_state_for_error(primary_exc),
                detail=str(primary_exc),
            )
            await self.usage_service.record(
                provider_slug=primary_slug,
                model_identifier=resolved_req.model or "unset",
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                duration_ms=duration_ms,
                success=False,
                fallback_used=False,
                error_message=str(primary_exc),
                request_type="stream",
                agent_slug=request.agent_slug,
                user_id=user_id,
                session=session,
            )

            # Never duplicate output if tokens were already streamed to the caller
            if emitted_delta or not self._is_fallback_eligible(primary_exc):
                yield AIStreamEvent(
                    event="error",
                    provider=primary_slug,
                    model=resolved_req.model or "",
                    error=str(primary_exc),
                )
                return

            fallback_target = self._resolve_fallback_provider(primary_slug, request)
            if fallback_target is None:
                yield AIStreamEvent(
                    event="error",
                    provider=primary_slug,
                    model=resolved_req.model or "",
                    error=str(primary_exc),
                )
                return

            fb_provider, fb_model = fallback_target
            fallback_used = True
            original_provider = primary_slug
            fallback_reason = str(primary_exc)

            yield AIStreamEvent(
                event="fallback",
                provider=fb_provider.slug,
                model=fb_model or "",
                fallback_used=True,
                original_provider=primary_slug,
                fallback_reason=fallback_reason,
            )

            fb_req = replace(resolved_req, provider=fb_provider.slug, model=fb_model)
            fb_started = perf_counter()
            try:
                async for evt in fb_provider.stream(fb_req):
                    if evt.event == "delta":
                        yield evt
                    elif evt.event == "done":
                        usage = evt.usage or TokenUsage()
                        cost = self.config_service.estimate_cost_usd(
                            evt.model,
                            usage.prompt_tokens,
                            usage.completion_tokens,
                        )
                        self.health_service.record_success(
                            fb_provider.slug,
                            latency_ms=evt.latency_ms,
                            model=evt.model,
                        )
                        await self.usage_service.record(
                            provider_slug=fb_provider.slug,
                            model_identifier=evt.model,
                            prompt_tokens=usage.prompt_tokens,
                            completion_tokens=usage.completion_tokens,
                            total_tokens=usage.total_tokens,
                            duration_ms=evt.latency_ms or round((perf_counter() - fb_started) * 1000, 2),
                            success=True,
                            fallback_used=True,
                            fallback_from_provider=primary_slug,
                            estimated_cost_usd=cost,
                            request_type="stream",
                            agent_slug=request.agent_slug,
                            user_id=user_id,
                            metadata={"fallback_reason": fallback_reason},
                            session=session,
                        )
                        evt.fallback_used = True
                        evt.original_provider = primary_slug
                        evt.fallback_reason = fallback_reason
                        yield evt
            except Exception as fb_exc:
                fb_duration = round((perf_counter() - fb_started) * 1000, 2)
                self.health_service.record_failure(
                    fb_provider.slug,
                    state=self._health_state_for_error(fb_exc),
                    detail=str(fb_exc),
                )
                await self.usage_service.record(
                    provider_slug=fb_provider.slug,
                    model_identifier=fb_model or "unset",
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_tokens=0,
                    duration_ms=fb_duration,
                    success=False,
                    fallback_used=True,
                    fallback_from_provider=primary_slug,
                    error_message=str(fb_exc),
                    request_type="stream",
                    agent_slug=request.agent_slug,
                    user_id=user_id,
                    session=session,
                )
                yield AIStreamEvent(
                    event="error",
                    provider=fb_provider.slug,
                    model=fb_model or "",
                    fallback_used=True,
                    original_provider=primary_slug,
                    error=str(fb_exc),
                )


def get_model_manager() -> AIModelManager:
    """Create an AIModelManager bound to shared configuration, health, and usage services."""
    return AIModelManager()
