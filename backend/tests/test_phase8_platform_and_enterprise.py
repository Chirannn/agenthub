"""Comprehensive Phase 8 unit and API integration tests for UX, Personalization, Projects, Notifications, Search, Analytics, and Multi-Tenant Enterprise RBAC."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.v1.endpoints.auth import get_current_user
from app.autonomy.performance import agent_performance_manager
from app.database.session import get_db_session
from app.main import app
from app.memory.ingestion import memory_ingestion_engine
from app.memory.schemas import MemoryCreateRequest
from app.memory.summarizer import conversation_summarizer
from app.orchestration.engine import get_orchestration_engine
from app.platform.notifications import notification_service
from app.platform.organizations import organization_service
from app.platform.preferences import user_preferences_service
from app.platform.projects import project_service
from app.tools.manager import tool_manager


@pytest.fixture(autouse=True)
def _reset_phase8_state():
    app.dependency_overrides.clear()
    user_preferences_service.reset()
    organization_service.reset()
    project_service.reset()
    notification_service.reset()
    conversation_summarizer.clear()
    memory_ingestion_engine.clear()
    agent_performance_manager.reset()
    yield
    app.dependency_overrides.clear()


def _mock_db():
    fake_session = AsyncMock()
    fake_session.add = MagicMock()
    fake_session.flush = AsyncMock()
    fake_session.commit = AsyncMock()
    fake_session.rollback = AsyncMock()
    fake_res = MagicMock()
    fake_res.scalar_one_or_none.return_value = None
    fake_res.scalars.return_value.all.return_value = []
    fake_session.execute = AsyncMock(return_value=fake_res)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db
    return fake_session


def test_user_preferences_separate_inferred_from_confirmed(client: TestClient) -> None:
    _mock_db()
    uid = uuid4()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uid, role="standard_user", username="alice", full_name="Alice"
    )

    res_get = client.get("/api/v1/users/me/preferences")
    assert res_get.status_code == 200
    assert res_get.json()["theme"] == "dark"

    # Record an inferred preference -> must NOT overwrite explicit setting silently
    user_preferences_service.record_inferred_preference(
        user_id=str(uid),
        key="preferred_response_format",
        value="concise",
        confidence=0.82,
    )
    res_after_infer = client.get("/api/v1/users/me/preferences").json()
    assert res_after_infer["preferred_response_format"] == "structured"
    assert len(res_after_infer["inferred_preferences"]) == 1

    # Explicitly confirm inferred preference
    res_confirm = client.post(
        "/api/v1/users/me/preferences/confirm-inferred",
        json={"key": "preferred_response_format", "accept": True},
    )
    assert res_confirm.status_code == 200
    assert res_confirm.json()["preferred_response_format"] == "concise"
    assert res_confirm.json()["inferred_preferences"] == []

    res_patch = client.patch(
        "/api/v1/users/me/preferences",
        json={"theme": "light", "interface_density": "compact"},
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["theme"] == "light"
    assert res_patch.json()["interface_density"] == "compact"


def test_projects_isolation_collaboration_and_organizations(client: TestClient) -> None:
    _mock_db()
    user_a = uuid4()
    user_b = uuid4()
    outsider = uuid4()
    active_user = {"id": user_a, "role": "standard_user", "username": "user_a"}

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=active_user["id"],
        role=active_user["role"],
        username=active_user["username"],
        full_name=active_user["username"],
    )

    # Create Organization A with user_a as org_admin
    res_org = client.post(
        "/api/v1/organizations",
        json={"name": "Acme AI", "slug": "acme-ai", "description": "Tenant A"},
    )
    assert res_org.status_code == 201
    org_id = res_org.json()["organization_id"]

    # Add user_b to Acme AI
    res_add = client.post(
        f"/api/v1/organizations/{org_id}/members",
        json={"user_id": str(user_b), "role": "developer"},
    )
    assert res_add.status_code == 201

    # Create project inside Acme AI
    res_proj = client.post(
        "/api/v1/projects",
        json={"name": "Alpha Project", "description": "Org workspace", "organization_id": org_id},
    )
    assert res_proj.status_code == 201
    proj_id = res_proj.json()["project_id"]

    # Inviting an outsider outside the organization is rejected
    res_ext = client.post(
        f"/api/v1/projects/{proj_id}/members",
        json={"user_id": str(outsider), "role": "viewer"},
    )
    assert res_ext.status_code == 403

    # Inviting org member user_b succeeds
    res_inv = client.post(
        f"/api/v1/projects/{proj_id}/members",
        json={"user_id": str(user_b), "role": "editor"},
    )
    assert res_inv.status_code == 201

    # Switch to outsider -> cannot access Acme AI org or Alpha Project
    active_user["id"] = outsider
    active_user["username"] = "outsider"
    assert client.get(f"/api/v1/organizations/{org_id}").status_code == 403
    assert client.get(f"/api/v1/projects/{proj_id}").status_code == 403

    # Switch to user_b -> can read project workspace and post comments, cannot delete project
    active_user["id"] = user_b
    active_user["username"] = "user_b"
    assert client.get(f"/api/v1/projects/{proj_id}/workspace").status_code == 200
    assert (
        client.post(
            f"/api/v1/projects/{proj_id}/comments",
            json={"content": "Reviewed architecture!"},
        ).status_code
        == 201
    )
    assert client.delete(f"/api/v1/projects/{proj_id}").status_code == 403


@pytest.mark.asyncio
async def test_notifications_search_analytics_and_admin_rbac(client: TestClient) -> None:
    _mock_db()
    user_a = uuid4()
    user_b = uuid4()
    admin_id = uuid4()
    active_user = {"id": user_a, "role": "standard_user", "username": "alice"}

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=active_user["id"],
        role=active_user["role"],
        username=active_user["username"],
        full_name=active_user["username"],
    )

    # Create user_a private memory, conversation, and notification; user_b private memory
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(content="Alice secret roadmap item phoenix", memory_type="semantic"),
        user_id=str(user_a),
    )
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(content="Bob confidential roadmap item phoenix", memory_type="semantic"),
        user_id=str(user_b),
    )
    conv = conversation_summarizer.create_conversation(
        user_id=str(user_a),
        title="Phoenix Architecture Session",
    )
    notif = await notification_service.notify(
        user_id=str(user_a),
        category="task",
        severity="success",
        title="Task completed",
        message="Phoenix run succeeded",
        resource_type="task",
        resource_id="t-1",
    )
    assert notif is not None

    # Search as user_a finds Alice's resources, NEVER Bob's
    res_search = client.get("/api/v1/search", params={"q": "phoenix"})
    assert res_search.status_code == 200
    hits = res_search.json()["results"]
    assert len(hits) >= 2
    assert all("Bob" not in h["excerpt"] for h in hits)

    # Conversation get & archive without duplicating records
    assert client.get(f"/api/v1/conversations/{conv['conversation_id']}").status_code == 200
    res_arch = client.patch(
        f"/api/v1/conversations/{conv['conversation_id']}",
        json={"status": "archived"},
    )
    assert res_arch.status_code == 200
    assert res_arch.json()["status"] == "archived"

    # Notifications isolation
    res_notifs = client.get("/api/v1/notifications")
    assert res_notifs.status_code == 200
    assert len(res_notifs.json()) == 1

    active_user["id"] = user_b
    assert (
        client.patch(
            f"/api/v1/notifications/{notif.notification_id}",
            json={"is_read": True},
        ).status_code
        == 403
    )

    active_user["id"] = user_a
    assert client.post("/api/v1/notifications/read-all").json()["marked_read"] == 1

    # Analytics uses real metrics
    await agent_performance_manager.record_execution("research", success=True, duration_ms=120.0, tokens=50)
    res_ana = client.get("/api/v1/analytics/overview")
    assert res_ana.status_code == 200
    assert res_ana.json()["agents"]["agents"][0]["agent_slug"] == "research"

    # Admin endpoints forbidden to standard user, allowed to super_admin
    assert client.get("/api/v1/admin/users").status_code == 403
    assert client.get("/api/v1/admin/audit-logs").status_code == 403

    active_user["id"] = admin_id
    active_user["role"] = "super_admin"
    assert client.get("/api/v1/admin/users").status_code == 200
    assert client.get("/api/v1/admin/system/health").status_code == 200
    assert client.get("/api/v1/admin/audit-logs").status_code == 200
    assert client.get("/api/v1/admin/usage").status_code == 200
