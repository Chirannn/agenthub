"""Phase 9 tests: security hardening, token revocation, probes, observability, governance, and concurrency load."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.api.v1.endpoints.auth import get_current_user
from app.core.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.security import (
    clear_revoked_tokens,
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.database.session import get_db_session
from app.main import app
from app.memory.ingestion import memory_ingestion_engine
from app.memory.schemas import MemoryCreateRequest
from app.memory.summarizer import conversation_summarizer
from app.platform.metrics import api_metrics
from app.platform.notifications import notification_service
from app.platform.preferences import user_preferences_service
from app.platform.projects import project_service


@pytest.fixture(autouse=True)
def _reset_phase9_state():
    app.dependency_overrides.clear()
    clear_revoked_tokens()
    api_metrics.reset()
    user_preferences_service.reset()
    project_service.reset()
    notification_service.reset()
    conversation_summarizer.clear()
    memory_ingestion_engine.clear()
    yield
    app.dependency_overrides.clear()
    clear_revoked_tokens()


def _mock_db(user_row=None):
    fake_session = AsyncMock()
    fake_session.add = MagicMock()
    fake_session.flush = AsyncMock()
    fake_session.commit = AsyncMock()
    fake_session.rollback = AsyncMock()
    fake_session.delete = AsyncMock()
    fake_res = MagicMock()
    fake_res.scalar_one_or_none.return_value = user_row
    fake_res.scalars.return_value.all.return_value = []
    fake_session.execute = AsyncMock(return_value=fake_res)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db
    return fake_session


def test_production_settings_validation_blocks_unsafe_defaults() -> None:
    with pytest.raises(ValidationError, match="wildcard"):
        Settings(
            APP_ENV="production",
            APP_DEBUG=False,
            APP_SECRET_KEY="x" * 40,
            DATABASE_URL="postgresql+psycopg://u:p@db:5432/agenthub",
            CORS_ORIGINS="*",
        )

    with pytest.raises(ValidationError, match="32 characters"):
        Settings(
            APP_ENV="production",
            APP_DEBUG=False,
            APP_SECRET_KEY="short-secret-key-20",
            DATABASE_URL="postgresql+psycopg://u:p@db:5432/agenthub",
            CORS_ORIGINS="https://app.example.com",
        )

    valid = Settings(
        APP_ENV="production",
        APP_DEBUG=False,
        APP_SECRET_KEY="s" * 48,
        DATABASE_URL="postgresql+psycopg://u:p@db:5432/agenthub",
        CORS_ORIGINS="https://app.example.com",
    )
    assert valid.is_production is True


def test_security_headers_and_payload_size_limit(client: TestClient) -> None:
    res = client.get("/api/v1/health/live")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in (res.headers.get("Permissions-Policy") or "")
    assert "frame-ancestors 'none'" in (res.headers.get("Content-Security-Policy") or "")
    assert res.headers.get("Cache-Control") == "no-store"

    oversized = client.post(
        "/api/v1/auth/login",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(50_000_000)},
    )
    assert oversized.status_code == 413


def test_jwt_refresh_rotation_and_logout_revocation(client: TestClient) -> None:
    uid = uuid4()
    user_obj = SimpleNamespace(
        id=uid,
        email="alice@agenthub.dev",
        username="alice",
        full_name="Alice Dev",
        role="standard_user",
        is_active=True,
        is_verified=True,
        created_at=datetime.now(timezone.utc),
    )
    _mock_db(user_row=user_obj)

    access_token = create_access_token(str(uid), role="standard_user")
    refresh_token = create_refresh_token(str(uid))

    # Refresh rotates refresh token and revokes the previous refresh token
    ref_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert ref_res.status_code == 200
    new_bundle = ref_res.json()
    assert new_bundle["access_token"] != access_token
    assert new_bundle["refresh_token"] != refresh_token

    with pytest.raises(AuthenticationError, match="revoked"):
        decode_token(refresh_token, expected_type="refresh")

    # Old access token works until logout revokes it
    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_bundle['access_token']}"},
    )
    assert me_res.status_code == 200

    logout_res = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": new_bundle["refresh_token"]},
        headers={"Authorization": f"Bearer {new_bundle['access_token']}"},
    )
    assert logout_res.status_code == 200
    assert logout_res.json()["revoked_tokens"] == 2

    # Subsequent calls with revoked token fail with 401
    revoked_me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_bundle['access_token']}"},
    )
    assert revoked_me.status_code == 401


def test_liveness_and_readiness_probes(client: TestClient) -> None:
    live_root = client.get("/live")
    live_api = client.get("/api/v1/health/live")
    assert live_root.status_code == 200
    assert live_api.status_code == 200
    assert live_root.json()["status"] == "alive"

    down_db = {"service": "sqlite", "type": "sqlite", "status": "unavailable", "available": False, "latency_ms": 1.0, "local_semantic_retrieval": False, "detail": "down"}
    with patch("app.services.health_service.check_database_health", AsyncMock(return_value=down_db)):
        not_ready = client.get("/ready")
        assert not_ready.status_code == 503
        assert not_ready.json()["ready"] is False

    ok_db = {"service": "sqlite", "type": "sqlite", "status": "connected", "available": True, "latency_ms": 1.2, "local_semantic_retrieval": True, "detail": "ok"}
    with patch("app.services.health_service.check_database_health", AsyncMock(return_value=ok_db)):
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        assert ready.json()["ready"] is True


def test_admin_metrics_rbac_and_telemetry(client: TestClient) -> None:
    _mock_db()
    client.get("/live")
    client.get("/api/v1/health/live")

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), role="standard_user", username="user1"
    )
    forbidden = client.get("/api/v1/admin/metrics")
    assert forbidden.status_code == 403

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), role="super_admin", username="admin"
    )
    ok = client.get("/api/v1/admin/metrics")
    assert ok.status_code == 200
    snapshot = ok.json()
    assert snapshot["total_requests"] >= 3
    assert "p95" in snapshot["latency_ms"]
    assert isinstance(snapshot["top_routes"], list)


@pytest.mark.asyncio
async def test_user_data_export_conversation_delete_and_account_deletion(client: TestClient) -> None:
    uid_a = uuid4()
    uid_b = uuid4()
    user_a = SimpleNamespace(
        id=uid_a,
        email="export-a@agenthub.dev",
        username="export_a",
        full_name="Export A",
        role="standard_user",
        is_active=True,
        hashed_password="$argon2id$should_never_leak",
        created_at=datetime.now(timezone.utc),
    )
    mock_session = _mock_db(user_row=user_a)

    # Seed owned conversation, memory, and project
    conv_a = conversation_summarizer.create_conversation(
        user_id=str(uid_a),
        title="Private Strategy Chat",
        initial_messages=[{"role": "user", "content": "Always keep secrets redacted."}],
    )
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="Remember Python 3.13 strict typing preference.",
            memory_type="long_term",
            policy_approved=True,
        ),
        user_id=str(uid_a),
        session=None,
    )

    # Cross-user conversation delete must fail with 403
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uid_b, role="standard_user", username="user_b"
    )
    cross_del = client.delete(f"/api/v1/conversations/{conv_a['conversation_id']}")
    assert cross_del.status_code == 403

    # Export as user A
    app.dependency_overrides[get_current_user] = lambda: user_a
    export_res = client.get("/api/v1/users/me/export")
    assert export_res.status_code == 200
    bundle = export_res.json()
    assert bundle["profile"]["email"] == "export-a@agenthub.dev"
    assert "hashed_password" not in bundle["profile"]
    assert len(bundle["conversations"]) == 1
    assert len(bundle["memories"]) == 1
    assert "embedding" not in bundle["memories"][0]

    # Delete conversation explicitly
    del_conv = client.delete(f"/api/v1/conversations/{conv_a['conversation_id']}")
    assert del_conv.status_code == 200
    assert del_conv.json()["deleted"] is True

    # Delete user A account (with real bearer token to assert revocation)
    token_a = create_access_token(str(uid_a), role="standard_user")
    app.dependency_overrides.pop(get_current_user, None)
    del_acct = client.delete(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert del_acct.status_code == 200
    assert del_acct.json()["deleted"] is True
    assert mock_session.delete.await_count == 1
    assert memory_ingestion_engine.get_user_records(str(uid_a)) == []
    assert conversation_summarizer.list_conversations(user_id=str(uid_a)) == []

    # Revoked bearer token must fail afterward
    after_del = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_a}"})
    assert after_del.status_code == 401


def test_concurrent_api_burst_and_metrics_stability(client: TestClient) -> None:
    """Execute concurrent requests across liveness and read routes and verify zero 5xx errors."""
    api_metrics.reset()
    total_calls = 40

    def _hit(idx: int) -> tuple[int, float]:
        path = "/live" if idx % 2 == 0 else "/api/v1/health/live"
        t0 = perf_counter()
        resp = client.get(path)
        return resp.status_code, (perf_counter() - t0) * 1000.0

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_hit, range(total_calls)))

    statuses = [code for code, _ in results]
    latencies = [ms for _, ms in results]
    assert all(code == 200 for code in statuses)
    assert max(latencies) < 2000.0

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), role="super_admin", username="admin"
    )
    metrics_res = client.get("/api/v1/admin/metrics")
    assert metrics_res.status_code == 200
    snap = metrics_res.json()
    assert snap["total_requests"] >= total_calls
    assert snap["errors_5xx"] == 0
