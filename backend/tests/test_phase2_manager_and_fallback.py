"""Phase 2 tests for AIModelManager, model selection, fallback, health, and usage metering."""

from unittest.mock import AsyncMock

import pytest

from app.core.config import Settings
from app.integrations.ai.base import (
    AIMessage,
    AIRequest,
    AIResponse,
    AIStreamEvent,
    ProviderHealthState,
    ProviderStatus,
    TokenUsage,
)
from app.integrations.ai.exceptions import (
    AllProvidersFailedError,
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderUnavailableError,
)
from app.integrations.ai.manager import AIModelManager
from app.integrations.ai.registry import AIProviderRegistry
from app.services.ai_config_service import AIConfigService
from app.services.ai_health_service import AIHealthService
from app.services.ai_usage_service import AIUsageService


def _build_test_manager():
    settings = Settings(
        APP_ENV="test",
        APP_SECRET_KEY="test-secret-key-for-agenthub-phase2-manager",
        GEMINI_API_KEY="gem-test-key",
        GEMINI_MODEL="gemini-test",
        GROQ_API_KEY="groq-test-key",
        GROQ_MODEL="groq-test",
        GEMINI_MAX_RETRIES=0,
        GROQ_MAX_RETRIES=0,
    )
    registry = AIProviderRegistry(settings=settings)
    config_svc = AIConfigService()
    config_svc._runtime_config = None
    # Seed explicit models into runtime config
    cfg = config_svc.get_runtime_config()
    cfg.default_provider = "gemini"
    cfg.default_models = {"gemini": "gemini-test", "groq": "groq-test"}
    cfg.fallback_enabled = True
    cfg.fallback_provider = "groq"
    cfg.approved_providers = ["gemini", "groq"]

    usage_svc = AIUsageService()
    health_svc = AIHealthService()
    manager = AIModelManager(
        registry=registry,
        config_service=config_svc,
        usage_service=usage_svc,
        health_service=health_svc,
    )
    return manager, registry, config_svc, usage_svc, health_svc


@pytest.mark.asyncio
async def test_controlled_fallback_gemini_to_groq_and_usage_tracking():
    manager, registry, config_svc, usage_svc, health_svc = _build_test_manager()
    gemini = registry.get("gemini")
    groq = registry.get("groq")
    assert gemini and groq

    gemini.generate = AsyncMock(
        side_effect=ProviderUnavailableError("Gemini 503", provider="gemini")
    )
    groq.generate = AsyncMock(
        return_value=AIResponse(
            provider="groq",
            model="groq-test",
            content="Fallback response from Groq",
            usage=TokenUsage(prompt_tokens=11, completion_tokens=7, total_tokens=18),
            latency_ms=22.0,
        )
    )

    result = await manager.generate(AIRequest(messages=[AIMessage(role="user", content="Ping")]))

    assert result.provider == "groq"
    assert result.fallback_used is True
    assert result.original_provider == "gemini"
    assert result.content == "Fallback response from Groq"

    summary = await usage_svc.get_summary()
    assert summary["totals"]["requests"] == 2
    assert summary["totals"]["successful_requests"] == 1
    assert summary["totals"]["failed_requests"] == 1
    assert summary["totals"]["fallback_events"] == 1
    assert summary["totals"]["total_tokens"] == 18
    assert len(summary["fallback_history"]) == 1

    snap = {item["slug"]: item for item in health_svc.get_snapshot(registry=registry)}
    assert snap["groq"]["last_success_at"] is not None


@pytest.mark.asyncio
async def test_no_fallback_on_authentication_failure_or_side_effects():
    manager, registry, _, _, _ = _build_test_manager()
    gemini = registry.get("gemini")
    groq = registry.get("groq")
    assert gemini and groq

    gemini.generate = AsyncMock(
        side_effect=ProviderAuthenticationError("Invalid key", provider="gemini")
    )
    groq.generate = AsyncMock()

    with pytest.raises(ProviderAuthenticationError):
        await manager.generate(AIRequest(messages=[AIMessage(role="user", content="Ping")]))
    groq.generate.assert_not_called()

    # Also never automatically replay requests marked has_side_effects=True
    gemini.generate = AsyncMock(
        side_effect=ProviderUnavailableError("Timeout", provider="gemini")
    )
    with pytest.raises(ProviderUnavailableError):
        await manager.generate(
            AIRequest(messages=[AIMessage(role="user", content="Mutate")], has_side_effects=True)
        )
    groq.generate.assert_not_called()


@pytest.mark.asyncio
async def test_unapproved_provider_rejected():
    manager, _, config_svc, _, _ = _build_test_manager()
    await config_svc.update_config(approved_providers=["gemini"], fallback_provider=None)

    with pytest.raises(ProviderConfigurationError):
        await manager.generate(
            AIRequest(provider="groq", messages=[AIMessage(role="user", content="Hi")])
        )


@pytest.mark.asyncio
async def test_all_providers_failed_raises_explicit_error():
    manager, registry, _, _, _ = _build_test_manager()
    gemini = registry.get("gemini")
    groq = registry.get("groq")
    assert gemini and groq

    gemini.generate = AsyncMock(side_effect=ProviderUnavailableError("Gem down", provider="gemini"))
    groq.generate = AsyncMock(side_effect=ProviderUnavailableError("Groq down", provider="groq"))

    with pytest.raises(AllProvidersFailedError) as exc_info:
        await manager.generate(AIRequest(messages=[AIMessage(role="user", content="Hi")]))
    assert len(exc_info.value.attempts) == 2


@pytest.mark.asyncio
async def test_stream_fallback_before_delta_and_no_duplicate_after_delta():
    manager, registry, _, _, _ = _build_test_manager()
    gemini = registry.get("gemini")
    groq = registry.get("groq")
    assert gemini and groq

    async def failing_gemini_stream(_req):
        raise ProviderUnavailableError("Pre-stream 503", provider="gemini")
        yield  # pragma: no cover

    async def working_groq_stream(_req):
        yield AIStreamEvent(event="delta", provider="groq", model="groq-test", delta="Recovered ")
        yield AIStreamEvent(
            event="done",
            provider="groq",
            model="groq-test",
            content="Recovered ",
            usage=TokenUsage(prompt_tokens=4, completion_tokens=1, total_tokens=5),
            latency_ms=10.0,
        )

    gemini.stream = failing_gemini_stream
    groq.stream = working_groq_stream

    events = [evt async for evt in manager.stream(AIRequest(messages=[AIMessage(role="user", content="Hi")]))]
    assert any(e.event == "fallback" and e.provider == "groq" for e in events)
    done = [e for e in events if e.event == "done"][0]
    assert done.fallback_used is True
    assert done.original_provider == "gemini"

    # Now simulate mid-stream failure AFTER a delta was already emitted -> must emit error, NOT duplicate!
    groq_called = False

    async def partial_then_fail_stream(_req):
        yield AIStreamEvent(event="delta", provider="gemini", model="gemini-test", delta="Partial")
        raise ProviderUnavailableError("Mid-stream drop", provider="gemini")

    async def groq_should_not_run(_req):
        nonlocal groq_called
        groq_called = True
        yield  # pragma: no cover

    gemini.stream = partial_then_fail_stream
    groq.stream = groq_should_not_run

    events2 = [evt async for evt in manager.stream(AIRequest(messages=[AIMessage(role="user", content="Hi")]))]
    assert groq_called is False
    assert events2[-1].event == "error"


@pytest.mark.asyncio
async def test_dynamic_agent_model_assignment_routing():
    manager, registry, config_svc, _, _ = _build_test_manager()
    groq = registry.get("groq")
    assert groq

    await config_svc.update_config(
        agent_assignments={"coding": {"provider": "groq", "model": "groq-code-model", "temperature": 0.1}}
    )
    groq.generate = AsyncMock(
        return_value=AIResponse(
            provider="groq",
            model="groq-code-model",
            content="def ok(): pass",
            usage=TokenUsage(prompt_tokens=6, completion_tokens=4, total_tokens=10),
            latency_ms=12.0,
        )
    )

    res = await manager.generate(
        AIRequest(messages=[AIMessage(role="user", content="Code")], agent_slug="coding")
    )
    assert res.provider == "groq"
    assert res.model == "groq-code-model"
    assert groq.generate.call_args.args[0].temperature == 0.1


@pytest.mark.asyncio
async def test_health_service_checks_and_never_fabricates_connected():
    _, registry, _, _, health_svc = _build_test_manager()
    gemini = registry.get("gemini")
    groq = registry.get("groq")
    assert gemini and groq

    gemini.validate_connection = AsyncMock(
        return_value=ProviderStatus(
            slug="gemini",
            name="Google Gemini",
            configured=True,
            model_configured=True,
            active_model="gemini-test",
            health=ProviderHealthState.CONNECTED,
            latency_ms=33.0,
            detail="OK",
        )
    )
    groq.validate_connection = AsyncMock(
        return_value=ProviderStatus(
            slug="groq",
            name="Groq",
            configured=True,
            model_configured=True,
            active_model="groq-test",
            health=ProviderHealthState.RATE_LIMITED,
            detail="429",
        )
    )

    await health_svc.check_all(registry=registry)
    snap = {item["slug"]: item for item in health_svc.get_snapshot(registry=registry)}
    assert snap["gemini"]["available"] is True
    assert snap["gemini"]["health"] == "connected"
    assert snap["groq"]["available"] is False
    assert snap["groq"]["health"] == "rate_limited"
    assert snap["groq"]["rate_limit_hits"] == 1
