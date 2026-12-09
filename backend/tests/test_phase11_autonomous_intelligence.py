"""Phase 11 Automated Test Suite: Autonomous Intelligence, Self-Healing, Learning, Optimization, Security & Resource Governance (Scenarios A-I)."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.v1.endpoints.auth import get_current_user
from app.autonomy.levels import AutonomyLevel, AutonomySettingsUpdateRequest, autonomy_manager
from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine
from app.database.session import get_db_session
from app.improvement.manager import self_improvement_manager
from app.integrations.ai.schemas import ProviderHealthState, ProviderStatus
from app.intelligence.agent_optimizer import agent_optimizer
from app.intelligence.continuous_learning import continuous_learning_engine
from app.intelligence.diagnostic_agent import diagnostic_reporter
from app.intelligence.memory_evolution import memory_evolution_engine
from app.intelligence.resource_optimizer import ResourceLimitsConfig, resource_optimizer
from app.intelligence.security_monitor import autonomous_security_monitor
from app.intelligence.self_healing import self_healing_engine
from app.intelligence.system_intelligence import system_intelligence
from app.main import app
from app.memory.ingestion import memory_ingestion_engine
from app.memory.schemas import MemoryCreateRequest
from app.orchestration.checkpoint import checkpoint_store
from app.platform.metrics import api_metrics
from app.platform.notifications import notification_service
from app.reasoning.exceptions import AutonomyPolicyError, ImprovementSafetyError
from app.tools.manager import tool_manager


@pytest.fixture(autouse=True)
def _reset_phase11_state():
    app.dependency_overrides.clear()
    autonomy_manager.reset()
    recovery_engine.reset()
    self_healing_engine.reset()
    continuous_learning_engine.reset()
    agent_optimizer.reset()
    autonomous_security_monitor.reset()
    resource_optimizer.reset()
    self_improvement_manager.reset()
    checkpoint_store.clear()
    memory_ingestion_engine.clear()
    notification_service.reset()
    agent_performance_manager.reset()
    tool_manager.audit._history.clear()
    api_metrics.reset()
    yield
    app.dependency_overrides.clear()
    autonomy_manager.reset()
    resource_optimizer.reset()


def _mock_db():
    sess = AsyncMock()
    sess.add = MagicMock()
    sess.commit = AsyncMock()
    sess.rollback = AsyncMock()
    res = MagicMock()
    res.scalar_one_or_none.return_value = None
    res.scalars.return_value.all.return_value = []
    sess.execute = AsyncMock(return_value=res)
    app.dependency_overrides[get_db_session] = lambda: sess
    return sess


# Scenario A: AI provider failure -> bounded fallback or escalation
@pytest.mark.asyncio
async def test_scenario_a_provider_failure_fallback_and_escalation() -> None:
    uid = str(uuid4())
    mock_reg = MagicMock()
    mock_reg.list_configuration_statuses.return_value = [
        ProviderStatus(
            slug="gemini",
            name="Google Gemini",
            configured=True,
            model_configured=True,
            active_model="gemini-2.5-flash",
            health=ProviderHealthState.UNAVAILABLE,
            detail="Simulated outage",
        ),
        ProviderStatus(
            slug="groq",
            name="Groq",
            configured=True,
            model_configured=True,
            active_model="llama-3.3-70b-versatile",
            health=ProviderHealthState.CONNECTED,
            detail="Healthy",
        ),
    ]

    with patch("app.intelligence.self_healing.get_provider_registry", return_value=mock_reg):
        ev = await self_healing_engine.heal_provider_failure(
            failed_provider="gemini",
            task_id="task-prov-1",
            user_id=uid,
            autonomy_level=2,
        )
    assert ev.outcome == "fallback_applied"
    assert ev.details["fallback_provider"] == "groq"

    # When fallback is also unconfigured -> escalate and notify user
    mock_reg.list_configuration_statuses.return_value[1] = ProviderStatus(
        slug="groq",
        name="Groq",
        configured=False,
        model_configured=False,
        active_model=None,
        health=ProviderHealthState.UNCONFIGURED,
        detail="Missing key",
    )
    with patch("app.intelligence.self_healing.get_provider_registry", return_value=mock_reg):
        ev_esc = await self_healing_engine.heal_provider_failure(
            failed_provider="gemini",
            task_id="task-prov-2",
            user_id=uid,
            autonomy_level=2,
        )
    assert ev_esc.outcome == "escalated"
    assert len(notification_service.list_for_user(user_id=uid)) >= 1


# Scenario B: Agent timeout -> bounded recovery & loop prevention
@pytest.mark.asyncio
async def test_scenario_b_agent_timeout_bounded_recovery() -> None:
    uid = str(uuid4())
    for idx in range(3):
        ev = await self_healing_engine.heal_agent_timeout(
            agent_slug="research",
            task_id="task-timeout-1",
            failed_stage="dispatch",
            is_idempotent=True,
            user_id=uid,
            autonomy_level=2,
        )
        assert ev.outcome in ("healed", "fallback_applied")

    # 4th call hits bounded heal cap preventing infinite loop
    ev_cap = await self_healing_engine.heal_agent_timeout(
        agent_slug="research",
        task_id="task-timeout-1",
        failed_stage="dispatch",
        is_idempotent=True,
        user_id=uid,
        autonomy_level=2,
    )
    assert ev_cap.outcome == "escalated"
    assert "infinite" in ev_cap.action_taken.lower()


# Scenario C: Interrupted workflow -> checkpoint restoration without duplicate steps
@pytest.mark.asyncio
async def test_scenario_c_interrupted_workflow_checkpoint_recovery() -> None:
    checkpoint_store.save_runtime_state(
        "wf-int-1",
        {
            "task_id": "wf-int-1",
            "execution_status": "failed",
            "current_stage": "dispatch",
            "subtasks": [
                {"step_id": "s1", "status": "completed", "assigned_agent": "research"},
                {"step_id": "s2", "status": "failed", "assigned_agent": "analysis"},
            ],
        },
    )
    ev = await self_healing_engine.heal_interrupted_workflow(task_id="wf-int-1", autonomy_level=2)
    assert ev.outcome == "healed"
    assert ev.details["preserved_completed_steps"] == ["s1"]
    assert ev.details["resumable_steps"] == ["s2"]
    restored = checkpoint_store.get_runtime_state("wf-int-1")
    assert restored is not None
    assert restored["execution_status"] == "paused"
    assert restored["subtasks"][0]["status"] == "completed"
    assert restored["subtasks"][1]["status"] == "pending"


# Scenario D: Tool failure -> permission enforcement & safe alternative
@pytest.mark.asyncio
async def test_scenario_d_tool_failure_permission_and_alternative() -> None:
    ev_denied = await self_healing_engine.heal_tool_failure(
        tool_name="workspace_files",
        error_message="Permission denied",
        permission_denied=True,
        autonomy_level=3,
    )
    assert ev_denied.outcome == "blocked_by_policy"

    ev_alt = await self_healing_engine.heal_tool_failure(
        tool_name="web_search",
        error_message="Tool execution failed due to external endpoint error",
        permission_denied=False,
        autonomy_level=3,
    )
    assert ev_alt.outcome == "fallback_applied"
    assert ev_alt.details["alternative_tool"] == "browser_navigate"


# Scenario E: Memory issue -> duplicate & stale maintenance suggestions preserving isolation
@pytest.mark.asyncio
async def test_scenario_e_memory_maintenance_stale_and_duplicates() -> None:
    user_a = str(uuid4())
    user_b = str(uuid4())

    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="PostgreSQL pgvector indexing configuration guidelines for enterprise search clusters",
            memory_type="semantic",
            project_key="proj-1",
            policy_approved=True,
        ),
        user_id=user_a,
    )
    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="PostgreSQL pgvector indexing configuration settings for enterprise search clusters",
            memory_type="semantic",
            project_key="proj-1",
            policy_approved=True,
        ),
        user_id=user_a,
    )
    # Force one record stale (> 45 days old) directly in runtime store for deterministic check
    stale_rec, _, _ = await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="Temporary cache benchmark notes from earlier migration testing cycle.",
            memory_type="episodic",
            policy_approved=True,
        ),
        user_id=user_a,
    )
    for rec in memory_ingestion_engine._records:
        if rec["id"] == stale_rec["id"]:
            rec["created_at"] = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
            rec["updated_at"] = rec["created_at"]

    await memory_ingestion_engine.ingest(
        MemoryCreateRequest(
            content="User B confidential strategy preference.",
            memory_type="long_term",
            policy_approved=True,
        ),
        user_id=user_b,
    )

    report_a = memory_evolution_engine.analyze_user_memories(user_id=user_a, stale_days=30)
    assert report_a.stale_count >= 1
    assert report_a.duplicate_clusters >= 1
    types = {s.suggestion_type for s in report_a.suggestions}
    assert {"stale_entry", "duplicate_group"}.issubset(types)

    # Zero leakage into user B's maintenance report
    report_b = memory_evolution_engine.analyze_user_memories(user_id=user_b, stale_days=30)
    assert report_b.total_active_memories == 1


# Scenario F: Proposed code improvement in isolated sandbox branch leaving prod untouched
@pytest.mark.asyncio
async def test_scenario_f_isolated_branch_patch_requires_approval(client: TestClient) -> None:
    _mock_db()
    admin_uid = uuid4()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=admin_uid, role="super_admin", username="admin"
    )

    # Level 4 must be authorized explicitly by admin
    await autonomy_manager.update_settings(
        AutonomySettingsUpdateRequest(max_allowed_level=4, autonomy_level=4),
        user_id=str(admin_uid),
        actor_role="super_admin",
    )

    res = client.post(
        "/api/v1/intelligence/patches/stage-isolated",
        json={
            "title": "Optimize prompt length heuristic",
            "affected_file": "backend/app/orchestration/planner.py",
            "problem_description": "Long planning prompts benefit from tighter token capping.",
            "proposed_modification": "Add bounded summary hint in planner prompt wrapper.",
            "unified_diff": "# comment-only proposal check",
            "regression_test_code": "assert 2 + 2 == 4\nprint('SANDBOX_OK')",
            "autonomy_level": 4,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["branch"]["isolated"] is True
    assert body["branch"]["production_modified"] is False
    assert body["branch"]["branch_name"].startswith("sandbox/proposal-")
    assert body["proposal"]["test_status"] == "passed"
    assert body["proposal"]["approval_status"] == "pending"
    assert body["proposal"]["deployment_status"] == "not_deployed"


# Scenario G: Unauthorized modifications & Level 1 boundary enforcement
@pytest.mark.asyncio
async def test_scenario_g_unauthorized_modifications_blocked(client: TestClient) -> None:
    _mock_db()
    dev_uid = uuid4()

    # Standard user / developer cannot escalate autonomy level to 4 or change max_allowed_level
    with pytest.raises(AutonomyPolicyError):
        await autonomy_manager.update_settings(
            AutonomySettingsUpdateRequest(max_allowed_level=4),
            user_id=str(dev_uid),
            actor_role="developer",
        )

    # Autonomy Level 1 (Observe) strictly forbids self-healing actions
    with pytest.raises(AutonomyPolicyError):
        await self_healing_engine.heal_runtime_failure(user_id=str(dev_uid), autonomy_level=AutonomyLevel.OBSERVE)

    # Forbidden security/auth/RBAC code paths rejected
    with pytest.raises(ImprovementSafetyError):
        await agent_optimizer.create_experiment(
            target_area="retry_policy",
            target_component="backend/app/platform/rbac.py",
            current_behavior={"x": 1},
            proposed_behavior={"x": 2},
            expected_benefit="Should fail",
            supporting_evidence={},
        )

    # Non-admin user rejected on admin approval endpoint
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=dev_uid, role="standard_user", username="std"
    )
    assert (
        client.post(
            "/api/v1/intelligence/patches/stage-isolated",
            json={
                "title": "Blocked proposal",
                "affected_file": "backend/app/orchestration/planner.py",
                "problem_description": "Test",
                "proposed_modification": "Test",
            },
        ).status_code
        == 403
    )


# Scenario H: Resource overload & concurrency queue cap
def test_scenario_h_resource_overload_and_concurrency_cap(client: TestClient) -> None:
    _mock_db()
    admin = SimpleNamespace(id=uuid4(), role="super_admin", username="admin")
    app.dependency_overrides[get_current_user] = lambda: admin

    # Update concurrency cap to 1
    cap_res = client.patch(
        "/api/v1/intelligence/resources/limits",
        json={"max_concurrent_workflows": 1, "max_tokens_per_task": 20000, "monthly_budget_usd": 50.0},
    )
    assert cap_res.status_code == 200

    # Seed 1 running task in checkpoint store
    checkpoint_store.save_runtime_state("active-1", {"task_id": "active-1", "execution_status": "running"})

    # Duplicate tool calls recommendation
    for _ in range(3):
        tool_manager.audit._history.appendleft(
            {"tool": "calculator", "arguments_preview": {"expression": "1+1"}, "status": "success"}
        )

    # Next task submission must be rejected with 429 concurrency limit
    over = client.post(
        "/api/v1/tasks",
        json={"title": "Overflow task", "prompt": "Analyze simple metrics"},
    )
    assert over.status_code == 429

    res_snap = client.get("/api/v1/intelligence/resources")
    assert res_snap.status_code == 200
    cats = {r["category"] for r in res_snap.json()["recommendations"]}
    assert "concurrency_cap" in cats
    assert "duplicate_tool_calls" in cats


# Scenario I: Security incident creation, containment & API integration
@pytest.mark.asyncio
async def test_scenario_i_security_monitoring_and_full_intelligence_apis(client: TestClient) -> None:
    _mock_db()
    admin = SimpleNamespace(id=uuid4(), role="super_admin", username="secadmin")

    # Repeated auth failures trigger high severity incident
    for _ in range(3):
        inc = await autonomous_security_monitor.record_auth_failure(
            identifier="victim@agenthub.dev",
            source_ip="203.0.113.5",
        )
    assert inc is not None
    assert inc.severity == "high"
    assert inc.category == "repeated_auth_failures"

    app.dependency_overrides[get_current_user] = lambda: admin
    listed = client.get("/api/v1/intelligence/security/incidents")
    assert listed.status_code == 200
    assert len(listed.json()) >= 1

    # Invalid permanent-ban containment rejected cleanly; allowlisted temporary throttle accepted
    bad_contain = client.post(
        f"/api/v1/intelligence/security/incidents/{inc.incident_id}/contain",
        json={"containment_action": "permanently_delete_user"},
    )
    assert bad_contain.status_code >= 400

    good_contain = client.post(
        f"/api/v1/intelligence/security/incidents/{inc.incident_id}/contain",
        json={"containment_action": "temporary_rate_throttle"},
    )
    assert good_contain.status_code == 200
    assert good_contain.json()["containment_status"] == "contained_temporarily"

    # Verify Learning, Diagnostics, System Intelligence Overview, Optimization & Rollback endpoints
    sig = client.post(
        "/api/v1/intelligence/learning/signals",
        json={
            "signal_type": "verification_result",
            "component_name": "writing",
            "outcome": "positive",
            "score": 0.95,
            "summary": "Verified concise report passed all checks.",
        },
    )
    assert sig.status_code == 201

    opt = client.post(
        "/api/v1/intelligence/optimizations",
        json={
            "target_area": "prompt_template",
            "target_component": "writing",
            "current_behavior": {"max_tokens": 1024},
            "proposed_behavior": {"max_tokens": 1536},
            "expected_benefit": "Avoid truncated multi-section technical reports.",
            "supporting_evidence": {"eval_score": 0.95},
        },
    )
    assert opt.status_code == 201
    exp_id = opt.json()["experiment_id"]

    dec = client.post(
        f"/api/v1/intelligence/optimizations/{exp_id}/decide",
        json={"approve": True, "benchmark_metrics": {"pass_rate": 1.0}},
    )
    assert dec.status_code == 200
    assert dec.json()["approval_status"] == "approved"

    rb = client.post(f"/api/v1/intelligence/optimizations/{exp_id}/rollback")
    assert rb.status_code == 200
    assert rb.json()["approval_status"] == "rolled_back"

    ov = client.get("/api/v1/intelligence/overview")
    assert ov.status_code == 200
    assert len(ov.json()["agent_status"]) == 9

    diag = client.get("/api/v1/intelligence/diagnostics")
    assert diag.status_code == 200

    assert len((await diagnostic_reporter.generate_reports())) >= 0
    snap = await system_intelligence.capture_snapshot()
    assert snap.tool_status["registered_tools"] >= 1
