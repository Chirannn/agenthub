"""Phase 3 REST API tests for Agent Registry, configuration permissions, and execution."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.agents.base.agent_registry import reset_agent_registry
from app.agents.communication import agent_message_bus
from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.main import app


@pytest.fixture(autouse=True)
def reset_agents_state():
    reset_agent_registry()
    agent_message_bus.clear()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()
    reset_agent_registry()
    agent_message_bus.clear()


def test_agent_registry_list_detail_status_capabilities_endpoints(client):
    res = client.get("/api/v1/agents")
    assert res.status_code == 200
    agents = res.json()
    assert len(agents) == 9

    detail = client.get("/api/v1/agents/planner")
    assert detail.status_code == 200
    assert detail.json()["slug"] == "planner"

    status_res = client.get("/api/v1/agents/planner/status")
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "IDLE"

    caps_res = client.get("/api/v1/agents/planner/capabilities")
    assert caps_res.status_code == 200
    assert "task_decomposition" in caps_res.json()["capabilities"]
    assert "input_schema" in caps_res.json()

    not_found = client.get("/api/v1/agents/nonexistent")
    assert not_found.status_code == 404


def test_agent_config_endpoint_requires_auth_and_role(client):
    assert client.put("/api/v1/agents/coding/config", json={"enabled": False}).status_code == 401

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid4(), role="viewer", is_active=True
    )
    assert client.put("/api/v1/agents/coding/config", json={"enabled": False}).status_code == 403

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

    with patch("app.api.v1.endpoints.agents.record_audit_event", AsyncMock()) as audit_mock:
        ok = client.put(
            "/api/v1/agents/coding/config",
            json={"enabled": False, "provider": "groq", "temperature": 0.1},
        )
    assert ok.status_code == 200
    assert ok.json()["enabled"] is False
    assert ok.json()["assigned_provider"] == "groq"
    audit_mock.assert_awaited_once()


def test_agent_execute_and_logs_endpoints(client):
    fake_session = AsyncMock()

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db

    res = client.post(
        "/api/v1/agents/tools/execute",
        json={
            "payload": {
                "prompt": "Compute 6*7",
                "action": "execute",
                "tool_name": "calculator",
                "arguments": {"expression": "6 * 7"},
            }
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "COMPLETED"
    assert body["output"]["tool_result"]["result"] == 42.0

    logs_res = client.get("/api/v1/agents/logs/executions")
    assert logs_res.status_code == 200
    assert len(logs_res.json()) == 1
    assert logs_res.json()[0]["agent_slug"] == "tools"
