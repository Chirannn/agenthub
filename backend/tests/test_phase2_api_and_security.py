"""Phase 2 API endpoint, SSE streaming, auth/permission, and security tests."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.integrations.ai.base import AIResponse, AIStreamEvent, TokenUsage
from app.main import app
from app.services.ai_config_service import ai_config_service
from app.services.ai_health_service import ai_health_service
from app.services.ai_usage_service import ai_usage_service


@pytest.fixture(autouse=True)
def reset_ai_singletons():
    ai_config_service.reset_cache()
    ai_health_service.reset()
    ai_usage_service.clear_memory()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()
    ai_config_service.reset_cache()
    ai_health_service.reset()
    ai_usage_service.clear_memory()


def test_models_providers_available_health_usage_endpoints(client):
    fake_session = AsyncMock()
    fake_result = MagicMock()
    fake_result.scalars.return_value.all.return_value = []
    fake_session.execute = AsyncMock(return_value=fake_result)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db

    providers_res = client.get("/api/v1/models/providers")
    assert providers_res.status_code == 200
    providers_data = providers_res.json()
    assert {p["slug"] for p in providers_data} == {"gemini", "groq"}
    # Never expose keys
    assert "api_key" not in providers_res.text.lower()

    avail_res = client.get("/api/v1/models/available")
    assert avail_res.status_code == 200

    health_res = client.get("/api/v1/models/health")
    assert health_res.status_code == 200

    usage_res = client.get("/api/v1/models/usage")
    assert usage_res.status_code == 200
    assert usage_res.json()["totals"]["requests"] == 0


def test_config_update_requires_authentication_and_authorized_role(client):
    # Unauthenticated request must return 401
    unauth = client.put("/api/v1/models/config", json={"default_provider": "groq"})
    assert unauth.status_code == 401

    # Viewer role must return 403
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), role="viewer", is_active=True
    )
    forbidden = client.put("/api/v1/models/config", json={"default_provider": "groq"})
    assert forbidden.status_code == 403

    # Authorized member role succeeds and records audit event
    fake_session = AsyncMock()
    fake_session.add = MagicMock()
    fake_res = MagicMock()
    fake_res.scalar_one_or_none.return_value = None
    fake_session.execute = AsyncMock(return_value=fake_res)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), role="member", is_active=True
    )

    with patch("app.api.v1.endpoints.models.record_audit_event", AsyncMock()) as audit_mock:
        ok = client.put(
            "/api/v1/models/config",
            json={
                "default_provider": "groq",
                "default_models": {"groq": "llama-3.3-70b-versatile"},
                "fallback_enabled": True,
                "fallback_provider": "gemini",
                "default_temperature": 0.4,
                "default_max_tokens": 1024,
            },
        )
    assert ok.status_code == 200
    body = ok.json()
    assert body["config"]["default_provider"] == "groq"
    assert body["config"]["default_models"]["groq"] == "llama-3.3-70b-versatile"
    audit_mock.assert_awaited_once()


def test_generate_and_sse_stream_endpoints(client):
    fake_session = AsyncMock()

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db

    fake_manager = MagicMock()
    fake_manager.generate = AsyncMock(
        return_value=AIResponse(
            provider="gemini",
            model="gemini-test",
            content="Unary OK",
            usage=TokenUsage(prompt_tokens=5, completion_tokens=2, total_tokens=7),
            latency_ms=15.0,
        )
    )

    async def fake_stream(*args, **kwargs):
        yield AIStreamEvent(event="status", provider="gemini", model="gemini-test")
        yield AIStreamEvent(event="delta", provider="gemini", model="gemini-test", delta="Chunk1 ")
        yield AIStreamEvent(
            event="done",
            provider="gemini",
            model="gemini-test",
            content="Chunk1 ",
            usage=TokenUsage(prompt_tokens=3, completion_tokens=2, total_tokens=5),
            latency_ms=12.0,
        )

    fake_manager.stream = fake_stream

    with patch("app.api.v1.endpoints.models.get_model_manager", return_value=fake_manager):
        gen_res = client.post(
            "/api/v1/models/generate",
            json={"messages": [{"role": "user", "content": "Hello"}]},
        )
        assert gen_res.status_code == 200
        assert gen_res.json()["content"] == "Unary OK"
        assert gen_res.json()["usage"]["total_tokens"] == 7

        with client.stream(
            "POST",
            "/api/v1/models/stream",
            json={"messages": [{"role": "user", "content": "Stream hello"}]},
        ) as stream_res:
            assert stream_res.status_code == 200
            raw = "".join(stream_res.iter_text())
            assert "event: delta" in raw
            assert "Chunk1 " in raw
            assert "event: done" in raw
