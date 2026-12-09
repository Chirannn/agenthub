"""Tests for root, health, system status, and WebSocket monitor endpoints."""

from unittest.mock import AsyncMock, patch


def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "AgentHub"
    assert data["phase"] == "Phase 21 — Self-Contained Local Runtime"
    assert data["health_url"] == "/api/v1/health"
    assert data["system_status_url"] == "/api/v1/system/status"


def test_health_endpoint_reports_real_degraded_state_when_services_down(client):
    fake_db = {
        "service": "sqlite",
        "type": "sqlite",
        "status": "unavailable",
        "available": False,
        "latency_ms": 1.2,
        "journal_mode": None,
        "foreign_keys_enabled": False,
        "database_path": None,
        "size_bytes": 0,
        "local_semantic_retrieval": False,
        "detail": "SQLite file unavailable",
    }
    with patch("app.services.health_service.check_database_health", AsyncMock(return_value=fake_db)):
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["dependencies"]["database"]["available"] is False
    assert payload["dependencies"]["cache"]["available"] is True
    assert payload["dependencies"]["queue"]["durable"] is False


def test_health_endpoint_healthy_when_dependencies_available(client):
    ok_db = {
        "service": "sqlite",
        "type": "sqlite",
        "status": "connected",
        "available": True,
        "latency_ms": 1.4,
        "journal_mode": "wal",
        "foreign_keys_enabled": True,
        "database_path": "data/agenthub.db",
        "size_bytes": 4096,
        "local_semantic_retrieval": True,
        "detail": "SQLite operational (journal=wal, foreign_keys=ON).",
    }
    with patch("app.services.health_service.check_database_health", AsyncMock(return_value=ok_db)):
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["dependencies"]["database"]["local_semantic_retrieval"] is True
    assert payload["dependencies"]["cache"]["available"] is True
    assert payload["dependencies"]["queue"]["available"] is True
    assert payload["dependencies"]["event_bus"]["available"] is True


def test_system_status_endpoint(client):
    ok_db = {
        "service": "sqlite",
        "type": "sqlite",
        "status": "connected",
        "available": True,
        "latency_ms": 1.5,
        "journal_mode": "wal",
        "foreign_keys_enabled": True,
        "database_path": "data/agenthub.db",
        "size_bytes": 4096,
        "local_semantic_retrieval": True,
        "detail": "ok",
    }
    with patch("app.services.health_service.check_database_health", AsyncMock(return_value=ok_db)):
        response = client.get("/api/v1/system/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "operational"
    assert payload["infrastructure"]["backend"]["available"] is True
    assert payload["infrastructure"]["database"]["type"] == "sqlite"
    assert payload["infrastructure"]["websocket"]["endpoint"] == "/api/v1/ws/monitor"
    assert {p["slug"] for p in payload["ai_providers"]} == {"gemini", "groq"}


def test_websocket_monitor_ping_pong(client):
    fake_db = {
        "service": "sqlite",
        "type": "sqlite",
        "status": "unavailable",
        "available": False,
        "latency_ms": 1.0,
        "local_semantic_retrieval": False,
        "detail": "down",
    }
    with patch("app.services.health_service.check_database_health", AsyncMock(return_value=fake_db)):
        with client.websocket_connect("/api/v1/ws/monitor") as ws:
            hello = ws.receive_json()
            assert hello["event"] == "connection.established"
            ws.send_text("ping")
            pong = ws.receive_json()
            assert pong["event"] == "pong"
