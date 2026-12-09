"""Phase 5 API, cross-user privacy, and multi-agent workflow memory integration tests."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.agents.base.agent_registry import build_default_agent_registry
from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.integrations.ai.base import AIResponse, TokenUsage
from app.main import app
from app.memory.ingestion import memory_ingestion_engine
from app.memory.retention import retention_manager
from app.memory.summarizer import conversation_summarizer
from app.orchestration.checkpoint import WorkflowCheckpointStore
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.schemas import TaskCreateRequest


@pytest.fixture(autouse=True)
def reset_phase5_stores():
    memory_ingestion_engine.clear()
    retention_manager.clear()
    conversation_summarizer.clear()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()
    memory_ingestion_engine.clear()
    retention_manager.clear()
    conversation_summarizer.clear()


def test_memory_and_conversation_api_auth_isolation_and_crud(client):
    user_a = uuid4()
    user_b = uuid4()

    fake_session = AsyncMock()
    fake_session.add = MagicMock()
    fake_res = MagicMock()
    fake_res.scalar_one_or_none.return_value = None
    fake_res.scalars.return_value.all.return_value = []
    fake_session.execute = AsyncMock(return_value=fake_res)

    async def override_db():
        yield fake_session

    app.dependency_overrides[get_db_session] = override_db

    # Unauthenticated calls must return 401
    assert client.get("/api/v1/memory").status_code == 401
    assert client.post("/api/v1/memory", json={"content": "Private note"}).status_code == 401
    assert client.get("/api/v1/conversations").status_code == 401

    # User A stores, searches, updates, and summarizes
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_a, role="member", is_active=True)

    created = client.post(
        "/api/v1/memory",
        json={
            "content": "Project AgentHub prefers strict TypeScript and FastAPI.",
            "memory_type": "long_term",
            "project_key": "agenthub",
        },
    )
    assert created.status_code == 201
    mem_id = created.json()["id"]

    stats = client.get("/api/v1/memory/stats")
    assert stats.status_code == 200
    assert stats.json()["total_memories"] == 1
    assert stats.json()["by_category"]["long_term"] == 1

    search = client.post(
        "/api/v1/memory/search",
        json={"query": "TypeScript FastAPI", "mode": "hybrid"},
    )
    assert search.status_code == 200
    assert len(search.json()["results"]) == 1

    patched = client.patch(
        f"/api/v1/memory/{mem_id}",
        json={"content": "Project AgentHub prefers strict TypeScript 5 and FastAPI."},
    )
    assert patched.status_code == 200
    assert "TypeScript 5" in patched.json()["content"]

    fb = client.post(
        "/api/v1/memory/feedback",
        json={"memory_id": mem_id, "helpful": True},
    )
    assert fb.status_code == 200
    assert fb.json()["feedback_score"] == 1

    conv_res = client.post(
        "/api/v1/conversations",
        json={
            "title": "Design session",
            "messages": [{"role": "user", "content": "We must keep all API keys server-side."}],
        },
    )
    assert conv_res.status_code == 201
    cid = conv_res.json()["conversation_id"]
    sum_res = client.post(f"/api/v1/conversations/{cid}/summarize")
    assert sum_res.status_code == 200
    assert len(sum_res.json()["constraints"]) >= 1

    # User B must NEVER access, search, update, or delete User A's memories or conversations
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_b, role="member", is_active=True)
    assert client.get("/api/v1/memory").json() == []
    assert client.get(f"/api/v1/memory/{mem_id}").status_code == 403
    assert client.patch(f"/api/v1/memory/{mem_id}", json={"content": "Hijack"}).status_code == 403
    assert client.delete(f"/api/v1/memory/{mem_id}").status_code == 403
    assert client.get(f"/api/v1/conversations/{cid}/summary").status_code == 403

    # User A deletes own memory cleanly
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user_a, role="member", is_active=True)
    assert client.delete(f"/api/v1/memory/{mem_id}").status_code == 200


@pytest.mark.asyncio
async def test_multi_agent_workflow_receives_prior_memory_and_ingests_episodic_outcome():
    seen_coding_contexts = []

    async def memory_aware_llm(request, **kwargs):
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "coding":
            seen_coding_contexts.append(prompt)
        if slug == "manager" and "Synthesize" in prompt:
            out = {"task_category": "coding", "summary": "done", "final_response": "Implemented with FastAPI conventions.", "ready_for_execution": True}
        elif slug == "manager":
            out = {"task_category": "coding", "summary": "Build endpoint", "final_response": "ok", "ready_for_execution": True}
        elif slug == "planner":
            out = {
                "objective": "Implement endpoint",
                "complexity": "low",
                "subtasks": [
                    {"step_id": "c1", "title": "Write endpoint", "assigned_agent": "coding", "instructions": "Implement FastAPI endpoint", "depends_on": [], "parallel_group": 1, "completion_criteria": "done"},
                ],
            }
        elif slug == "coding":
            out = {"language": "python", "task_mode": "generate", "explanation": "ok", "code": "def ok(): return True"}
        elif slug == "verification":
            out = {"verification_status": "PASS", "passed_checks": ["Followed conventions"], "failed_checks": []}
        else:
            out = {}
        return AIResponse("gemini", "gemini-test", json.dumps(out), TokenUsage(4, 4, 8), 5.0)

    user_id = str(uuid4())
    # Seed a prior project convention memory for user_id
    from app.memory.schemas import MemoryCreateRequest

    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="Project convention: FastAPI endpoints must return Pydantic schemas.",
            memory_type="semantic",
            project_key="agenthub",
        ),
        user_id=user_id,
    )

    mgr = MagicMock()
    mgr.generate = AsyncMock(side_effect=memory_aware_llm)
    reg = build_default_agent_registry(model_manager=mgr)
    engine = OrchestrationEngine(registry=reg, store=WorkflowCheckpointStore())

    state = await engine.create_task(
        TaskCreateRequest(
            title="Implement FastAPI endpoint",
            prompt="Implement a FastAPI endpoint following project conventions",
            permissions={
                "allow_memory_read": True,
                "allow_memory_write": True,
                "require_approval_for_consequential": False,
                "project_key": "agenthub",
            },
        ),
        user_id=user_id,
        run_in_background=False,
    )

    assert state["execution_status"] == "completed"
    assert len(state["memory_context"]) >= 1
    assert "Pydantic schemas" in seen_coding_contexts[0]

    # Verify episodic completion memory was ingested for future tasks
    episodic = [m for m in memory_ingestion_engine.get_user_records(user_id) if m["memory_type"] == "episodic"]
    assert len(episodic) == 1
    assert "Implemented with FastAPI conventions" in episodic[0]["content"]
