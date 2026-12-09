"""Phase 4 API endpoint, SSE event stream, user isolation, pause/cancel, and persistence tests."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.agents.base.agent_registry import build_default_agent_registry
from app.api.v1.endpoints.auth import get_current_user, get_optional_current_user
from app.database.session import get_db_session
from app.integrations.ai.base import AIResponse, TokenUsage
from app.main import app
from app.orchestration.checkpoint import WorkflowCheckpointStore
from app.orchestration.engine import OrchestrationEngine
import app.api.v1.endpoints.tasks as tasks_endpoint


@pytest.fixture
def isolated_engine():
    async def fast_llm(request, **kwargs):
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "manager" and "Synthesize" in prompt:
            out = {"task_category": "analysis", "summary": "ok", "final_response": "API Workflow Complete", "ready_for_execution": True}
        elif slug == "manager":
            out = {"task_category": "analysis", "summary": "Analyze via API", "final_response": "ok", "ready_for_execution": True}
        elif slug == "planner":
            out = {
                "objective": "Single step analysis",
                "complexity": "low",
                "subtasks": [
                    {"step_id": "a1", "title": "Analyze", "assigned_agent": "analysis", "instructions": "Analyze", "depends_on": [], "parallel_group": 1, "completion_criteria": "done"},
                ],
            }
        elif slug == "analysis":
            out = {"mode": "comparative", "conclusions": ["OK"], "supporting_evidence": ["E"], "summary": "Analyzed"}
        elif slug == "verification":
            out = {"verification_status": "PASS", "passed_checks": ["All OK"], "failed_checks": []}
        else:
            out = {}
        return AIResponse("gemini", "gemini-test", json.dumps(out), TokenUsage(3, 3, 6), 4.0)

    mgr = MagicMock()
    mgr.generate = AsyncMock(side_effect=fast_llm)
    reg = build_default_agent_registry(model_manager=mgr)
    store = WorkflowCheckpointStore()
    engine = OrchestrationEngine(registry=reg, store=store)

    orig = tasks_endpoint.get_orchestration_engine
    tasks_endpoint.get_orchestration_engine = lambda: engine
    yield engine, store
    tasks_endpoint.get_orchestration_engine = orig
    engine.reset()
    app.dependency_overrides.clear()


def test_task_api_lifecycle_sse_and_user_isolation(client, isolated_engine):
    engine, store = isolated_engine
    user_a_id = uuid4()
    user_b_id = uuid4()

    fake_session = AsyncMock()
    fake_session.add = MagicMock()
    fake_res = MagicMock()
    fake_res.scalar_one_or_none.return_value = None
    fake_res.scalars.return_value.all.return_value = []
    fake_session.execute = AsyncMock(return_value=fake_res)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_optional_current_user] = lambda: SimpleNamespace(id=user_a_id, role="member", is_active=True)

    create_res = client.post(
        "/api/v1/tasks",
        json={
            "title": "Analyze API task",
            "prompt": "Analyze multi-agent architecture",
            "permissions": {"require_approval_for_consequential": False},
        },
    )
    assert create_res.status_code == 201
    task_id = create_res.json()["task_id"]

    # Stream SSE events until terminal completion
    with client.stream("GET", f"/api/v1/tasks/{task_id}/events") as sse:
        assert sse.status_code == 200
        body = "".join(sse.iter_text())
        assert "task.created" in body
        assert "task.completed" in body

    wf_res = client.get(f"/api/v1/tasks/{task_id}/workflow")
    assert wf_res.status_code == 200
    assert wf_res.json()["execution_status"] == "completed"
    assert "API Workflow Complete" in wf_res.json()["final_response"]

    list_res = client.get("/api/v1/tasks")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    # User B must NOT be able to view or cancel User A's task
    app.dependency_overrides[get_optional_current_user] = lambda: SimpleNamespace(id=user_b_id, role="member", is_active=True)
    assert client.get(f"/api/v1/tasks/{task_id}").status_code == 403
    assert client.get(f"/api/v1/tasks/{task_id}/workflow").status_code == 403
    assert client.post(f"/api/v1/tasks/{task_id}/cancel").status_code == 403
    assert client.get("/api/v1/tasks").json() == []


@pytest.mark.asyncio
async def test_pause_resume_cancel_and_restart_recovery(isolated_engine):
    engine, store = isolated_engine

    # Seed a persisted running task into fake DB and test recover_interrupted_tasks
    task_id = str(uuid4())
    persisted_state = {
        "task_id": task_id,
        "user_id": str(uuid4()),
        "original_user_request": "Recover me",
        "task_objective": "Recoverable task",
        "execution_status": "running",
        "current_stage": "execution",
        "subtasks": [{"step_id": "a1", "title": "Analyze", "assigned_agent": "analysis", "instructions": "Analyze", "depends_on": [], "parallel_group": 1, "status": "pending"}],
        "timestamps": {"created_at": "2026-12-07T00:00:00+00:00"},
    }
    fake_row = SimpleNamespace(
        id=task_id,
        status="running",
        workflow_state=persisted_state,
        checkpoint_data={"events": []},
    )
    fake_session = AsyncMock()
    fake_res = MagicMock()
    fake_res.scalars.return_value.all.return_value = [fake_row]
    fake_res.scalar_one_or_none.return_value = None
    fake_session.execute = AsyncMock(return_value=fake_res)
    fake_session.add = MagicMock()

    recovered_ids = await engine.recover_interrupted_tasks(session=fake_session)
    assert task_id in recovered_ids
    recovered = store.get_runtime_state(task_id)
    assert recovered is not None
    assert recovered["execution_status"] == "paused"

    # Resume recovered task to completion
    owner_id = persisted_state["user_id"]
    completed = await engine.resume_task(task_id, user_id=owner_id, run_in_background=False)
    assert completed["execution_status"] == "completed"

    # Test cancel on a newly paused task
    t2 = str(uuid4())
    store.save_runtime_state(
        t2,
        {
            "task_id": t2,
            "user_id": owner_id,
            "original_user_request": "Cancel me",
            "execution_status": "paused",
            "current_stage": "paused",
            "subtasks": [],
            "timestamps": {},
        },
    )
    cancelled = await engine.cancel_task(t2, user_id=owner_id)
    assert cancelled["execution_status"] == "cancelled"
