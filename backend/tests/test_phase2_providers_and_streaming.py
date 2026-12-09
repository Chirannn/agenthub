"""Phase 2 tests for Gemini & Groq adapters, system instructions, history, and SSE streaming."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.integrations.ai.base import AIMessage, AIRequest, ProviderHealthState
from app.integrations.ai.exceptions import (
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderRateLimitError,
)
from app.integrations.ai.providers.gemini import GeminiProvider
from app.integrations.ai.providers.groq import GroqProvider


class _FakeStreamResponse:
    def __init__(self, status_code: int, lines: list[str], headers: dict | None = None):
        self.status_code = status_code
        self._lines = lines
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def aiter_lines(self):
        for line in self._lines:
            yield line


@pytest.mark.asyncio
async def test_gemini_system_instruction_and_history_payload():
    provider = GeminiProvider(api_key="secret-gem-key", default_model="gemini-test")
    captured = {}

    async def fake_request(self, method, url, *, headers=None, params=None, json_body=None):
        captured["headers"] = headers
        captured["json"] = json_body
        return {
            "candidates": [{"content": {"parts": [{"text": "Answer"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 5, "totalTokenCount": 25},
        }, 14.5

    with patch.object(GeminiProvider, "_request_with_retries", fake_request):
        res = await provider.generate(
            AIRequest(
                system_instruction="Be concise.",
                messages=[
                    AIMessage(role="user", content="Hello"),
                    AIMessage(role="assistant", content="Hi!"),
                    AIMessage(role="user", content="Question"),
                ],
                temperature=0.2,
                max_tokens=512,
            )
        )

    assert captured["json"]["systemInstruction"]["parts"][0]["text"] == "Be concise."
    assert [c["role"] for c in captured["json"]["contents"]] == ["user", "model", "user"]
    assert res.usage.total_tokens == 25
    assert res.latency_ms == 14.5


@pytest.mark.asyncio
async def test_gemini_auth_failure_not_retried_and_sanitized():
    provider = GeminiProvider(api_key="super-secret-key", default_model="gemini-test", max_retries=2)
    calls = 0

    async def fake_http_request(self, method, url, **kwargs):
        nonlocal calls
        calls += 1
        resp = MagicMock()
        resp.status_code = 401
        resp.headers = {}
        return resp

    with patch("httpx.AsyncClient.request", fake_http_request):
        with pytest.raises(ProviderAuthenticationError) as exc_info:
            await provider.generate(AIRequest(messages=[AIMessage(role="user", content="Hi")]))

    assert calls == 1  # Never retry auth failures
    assert "super-secret-key" not in str(exc_info.value)

    with patch("httpx.AsyncClient.request", fake_http_request):
        status = await provider.validate_connection()
    assert status.health == ProviderHealthState.AUTH_FAILED


@pytest.mark.asyncio
async def test_gemini_streaming_yields_progressive_deltas_and_usage():
    provider = GeminiProvider(api_key="gem-key", default_model="gemini-test")
    sse_lines = [
        "data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": "Hello "}]}}]}),
        "data: " + json.dumps({
            "candidates": [{"content": {"parts": [{"text": "world!"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 8, "candidatesTokenCount": 2, "totalTokenCount": 10},
        }),
    ]
    fake_client = MagicMock()
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)
    fake_client.stream = MagicMock(return_value=_FakeStreamResponse(200, sse_lines))

    with patch("httpx.AsyncClient", return_value=fake_client):
        events = [evt async for evt in provider.stream(AIRequest(messages=[AIMessage(role="user", content="Hi")]))]

    deltas = [e.delta for e in events if e.event == "delta"]
    done = [e for e in events if e.event == "done"][0]
    assert deltas == ["Hello ", "world!"]
    assert done.content == "Hello world!"
    assert done.usage.total_tokens == 10


@pytest.mark.asyncio
async def test_groq_streaming_and_rate_limit_classification():
    provider = GroqProvider(api_key="groq-key", default_model="groq-test", max_retries=0)
    sse_lines = [
        "data: " + json.dumps({"choices": [{"delta": {"content": "Fast "}}]}),
        "data: " + json.dumps({"choices": [{"delta": {"content": "stream"}}]}),
        "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}}),
        "data: [DONE]",
    ]
    fake_client = MagicMock()
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)
    fake_client.stream = MagicMock(return_value=_FakeStreamResponse(200, sse_lines))

    with patch("httpx.AsyncClient", return_value=fake_client):
        events = [evt async for evt in provider.stream(AIRequest(messages=[AIMessage(role="user", content="Hi")]))]

    assert [e.delta for e in events if e.event == "delta"] == ["Fast ", "stream"]
    done = [e for e in events if e.event == "done"][0]
    assert done.usage.total_tokens == 7

    # Rate limit check
    rl_client = MagicMock()
    rl_client.__aenter__ = AsyncMock(return_value=rl_client)
    rl_client.__aexit__ = AsyncMock(return_value=False)
    rl_client.stream = MagicMock(return_value=_FakeStreamResponse(429, [], headers={"Retry-After": "1"}))
    with patch("httpx.AsyncClient", return_value=rl_client):
        with pytest.raises(ProviderRateLimitError):
            async for _ in provider.stream(AIRequest(messages=[AIMessage(role="user", content="Hi")])):
                pass


@pytest.mark.asyncio
async def test_unconfigured_provider_raises_configuration_error():
    provider = GeminiProvider(api_key="", default_model="")
    with pytest.raises(ProviderConfigurationError):
        async for _ in provider.stream(AIRequest(messages=[AIMessage(role="user", content="Hi")])):
            pass
