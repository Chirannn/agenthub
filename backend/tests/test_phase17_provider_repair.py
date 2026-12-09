"""Phase 17: Provider repair, fallback, circuit breaker, diagnostics, and live inference tests."""

from unittest.mock import AsyncMock, patch

import pytest

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_registry import get_agent_registry
from app.agents.base.agent_state import AgentLifecycleState
from app.core.config import Settings, get_settings
from app.integrations.ai.base import AIMessage, AIRequest, AIResponse, ProviderHealthState, TokenUsage
from app.integrations.ai.exceptions import (
    AllProvidersFailedError,
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from app.integrations.ai.manager import AIModelManager
from app.integrations.ai.providers.gemini import GeminiProvider
from app.integrations.ai.providers.groq import GroqProvider
from app.integrations.ai.registry import AIProviderRegistry, get_provider_registry
from app.services.ai_health_service import AIHealthService


def _build_test_registry() -> AIProviderRegistry:
    return AIProviderRegistry(
        settings=Settings(
            APP_ENV="test",
            GEMINI_API_KEY="test-gemini-key",
            GEMINI_MODEL="gemini-3.5-flash-lite",
            GROQ_API_KEY="test-groq-key",
            GROQ_MODEL="qwen/qwen3.8-27b",
        )
    )


@pytest.mark.asyncio
async def test_phase17_live_gemini_and_groq_connectivity_if_configured():
    """Verify real Gemini & Groq API auth and models when live keys are present in env."""
    settings = get_settings()
    if not settings.GEMINI_API_KEY or not settings.GROQ_API_KEY:
        pytest.skip("Live API keys are cleared by pytest test harness; validated via standalone live script.")

    reg = get_provider_registry()
    g_status = await reg.get("gemini").validate_connection()
    assert g_status.health == ProviderHealthState.CONNECTED
    q_status = await reg.get("groq").validate_connection()
    assert q_status.health == ProviderHealthState.CONNECTED


@pytest.mark.asyncio
async def test_phase17_fallback_circuit_breaker_and_diagnostics():
    """Verify fallback on retryable errors, circuit breaker routing, and secret-safe diagnostics."""
    reg = _build_test_registry()
    health = AIHealthService()
    health.reset()
    mgr = AIModelManager(registry=reg, health_service=health)

    fb_ok = AIResponse(
        provider="groq",
        model="qwen/qwen3.8-27b",
        content="def is_prime(n): return n > 1",
        usage=TokenUsage(prompt_tokens=10, completion_tokens=12, total_tokens=22),
        latency_ms=42.0,
    )
    with (
        patch.object(GeminiProvider, "generate", new=AsyncMock(side_effect=ProviderUnavailableError("503", provider="gemini"))),
        patch.object(GroqProvider, "generate", new=AsyncMock(return_value=fb_ok)),
    ):
        res = await mgr.generate(AIRequest(messages=[AIMessage(role="user", content="Write is_prime")]))
    assert res.fallback_used is True
    assert res.provider == "groq"
    assert res.raw_metadata["provider_used"] == "groq"
    assert "request_id" in res.raw_metadata

    # Circuit breaker opens after 3 failures and routes directly to groq
    for _ in range(3):
        health.record_failure("gemini", state=ProviderHealthState.UNAVAILABLE, detail="503")
    assert health.is_circuit_open("gemini") is True
    with (
        patch.object(GeminiProvider, "generate", new=AsyncMock(side_effect=AssertionError("Should skip open circuit"))),
        patch.object(GroqProvider, "generate", new=AsyncMock(return_value=fb_ok)),
    ):
        cb_res = await mgr.generate(AIRequest(messages=[AIMessage(role="user", content="Hello")]))
    assert cb_res.provider == "groq"

    # Both providers fail -> structured safe diagnostics without secrets
    health.reset()
    with (
        patch.object(GeminiProvider, "generate", new=AsyncMock(side_effect=ProviderRateLimitError("429", provider="gemini"))),
        patch.object(GroqProvider, "generate", new=AsyncMock(side_effect=ProviderUnavailableError("503", provider="groq"))),
    ):
        with pytest.raises(AllProvidersFailedError) as exc_info:
            await mgr.generate(AIRequest(messages=[AIMessage(role="user", content="hi")]))
    diag = exc_info.value.diagnostics
    assert diag["final_status"] == "failed"
    assert diag["primary_provider"]["name"] == "gemini"
    assert diag["fallback_provider"]["name"] == "groq"
    assert "test-gemini-key" not in str(diag)
    assert "test-groq-key" not in str(diag)


@pytest.mark.asyncio
async def test_phase17_invalid_model_auth_no_retry_and_empty_response_guard():
    """Verify placeholder GROQ_MODEL='Groq' rejection, non-retryable auth errors, and empty response rejection."""
    groq_bad = GroqProvider(api_key="test-key", default_model="Groq")
    with pytest.raises(ProviderConfigurationError):
        await groq_bad.generate(AIRequest(messages=[AIMessage(role="user", content="hi")]))
    bad_status = await groq_bad.validate_connection()
    assert bad_status.health == ProviderHealthState.ERROR

    reg = _build_test_registry()
    health = AIHealthService()
    health.reset()
    mgr = AIModelManager(registry=reg, health_service=health)

    # Auth error must never trigger fallback
    with (
        patch.object(GeminiProvider, "generate", new=AsyncMock(side_effect=ProviderAuthenticationError("Invalid key", provider="gemini"))),
        patch.object(GroqProvider, "generate", new=AsyncMock(side_effect=AssertionError("Fallback must not run on auth error"))),
    ):
        with pytest.raises(ProviderAuthenticationError):
            await mgr.generate(AIRequest(messages=[AIMessage(role="user", content="hi")]))

    # Empty response from Gemini raises ProviderUnavailableError and triggers fallback
    with patch.object(GeminiProvider, "_request_with_retries", new=AsyncMock(return_value=({"candidates": []}, 10.0))):
        with pytest.raises(ProviderUnavailableError):
            await reg.get("gemini").generate(AIRequest(messages=[AIMessage(role="user", content="hi")]))


@pytest.mark.asyncio
async def test_phase17_coding_agent_through_shared_manager():
    """Verify Coding Agent produces structured output through shared AIModelManager."""
    reg = get_agent_registry()
    ctx = AgentExecutionContext(task_id="p17-coding", user_id="u-p17")
    fake = AIResponse(
        provider="groq",
        model="qwen/qwen3.8-27b",
        content='{"language": "python", "task_mode": "generate", "explanation": "Checks evenness.", "code": "def is_even(n: int) -> bool:\\n    return n % 2 == 0\\n", "tests_code": "assert is_even(4)", "verified_execution": false}',
        usage=TokenUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
        latency_ms=20.0,
    )
    with patch("app.integrations.ai.manager.AIModelManager.generate", new=AsyncMock(return_value=fake)):
        coding_res = await reg.execute_agent(
            "coding",
            {"prompt": "Write a Python function is_even(n: int) -> bool.", "language": "python", "run_in_sandbox": False},
            context=ctx,
        )
    assert coding_res.status == AgentLifecycleState.COMPLETED
    assert "is_even" in coding_res.output["code"]
