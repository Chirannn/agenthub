"""Mock-based tests for Cloud AI provider adapters and registry."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.exceptions import AIProviderError
from app.integrations.ai.base import AIMessage, AIRequest, ProviderHealthState
from app.integrations.ai.gemini import GeminiProvider
from app.integrations.ai.groq import GroqProvider
from app.integrations.ai.registry import AIProviderRegistry


def test_unconfigured_providers_report_unconfigured_honestly():
    provider = GeminiProvider(api_key="", default_model="")
    status = provider.configuration_status()
    assert status.configured is False
    assert status.health == ProviderHealthState.UNCONFIGURED


@pytest.mark.asyncio
async def test_gemini_validate_connection_mocked():
    provider = GeminiProvider(api_key="test-gemini-key", default_model="gemini-test-model")

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"models": [{"name": "models/gemini-test-model"}]}

    with patch("httpx.AsyncClient.request", AsyncMock(return_value=mock_response)):
        status = await provider.validate_connection()

    assert status.configured is True
    assert status.health == ProviderHealthState.CONNECTED
    assert "test-gemini-key" not in status.detail


@pytest.mark.asyncio
async def test_gemini_generate_parses_tokens_and_content():
    provider = GeminiProvider(api_key="test-gemini-key", default_model="gemini-test-model")
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {"parts": [{"text": "Hello from Gemini"}]},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 12,
            "candidatesTokenCount": 4,
            "totalTokenCount": 16,
        },
    }

    with patch("httpx.AsyncClient.request", AsyncMock(return_value=mock_response)):
        result = await provider.generate(AIRequest(messages=[AIMessage(role="user", content="Hi")]))

    assert result.provider == "gemini"
    assert result.content == "Hello from Gemini"
    assert result.usage.total_tokens == 16


@pytest.mark.asyncio
async def test_groq_generate_parses_tokens_and_handles_missing_key():
    unconfigured = GroqProvider(api_key="", default_model="groq-test-model")
    with pytest.raises(AIProviderError):
        await unconfigured.generate(AIRequest(messages=[AIMessage(role="user", content="Hi")]))

    provider = GroqProvider(api_key="test-groq-key", default_model="groq-test-model")
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "id": "chatcmpl-123",
        "choices": [{"message": {"content": "Hello from Groq"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }

    with patch("httpx.AsyncClient.request", AsyncMock(return_value=mock_response)):
        result = await provider.generate(AIRequest(messages=[AIMessage(role="user", content="Hi")]))

    assert result.provider == "groq"
    assert result.content == "Hello from Groq"
    assert result.usage.total_tokens == 15


def test_registry_exposes_gemini_and_groq_without_secrets():
    registry = AIProviderRegistry()
    statuses = registry.list_configuration_statuses()
    slugs = [s.slug for s in statuses]
    assert slugs == ["gemini", "groq"]
