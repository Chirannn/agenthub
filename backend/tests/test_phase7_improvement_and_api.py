"""Tests for Phase 7 Self-Improvement, Sandbox Validation, Change Governance, and REST APIs."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.v1.endpoints.auth import get_current_user
from app.autonomy.levels import autonomy_manager
from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine
from app.database.session import get_db_session
from app.improvement.manager import SelfImprovementManager, self_improvement_manager
from app.improvement.schemas import CreateProposalRequest
from app.main import app
from app.reasoning.engine import reasoning_engine
from app.reasoning.evaluator import self_evaluation_engine
from app.reasoning.exceptions import ImprovementSafetyError


@pytest.fixture(autouse=True)
def _reset_phase7_state():
    app.dependency_overrides.clear()
    agent_performance_manager.reset()
    recovery_engine.reset()
    self_evaluation_engine.reset()
    reasoning_engine.reset()
    autonomy_manager.reset()
    self_improvement_manager.reset()
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_improvement_safety_boundaries_and_sandbox_lifecycle() -> None:
    mgr = SelfImprovementManager()

    # Forbid self-modification of security, auth, permissions, or audit files
    for forbidden in (
        "backend/app/core/security.py",
        "backend/app/api/v1/endpoints/auth.py",
        "backend/app/tools/permissions.py",
        "backend/app/services/audit_service.py",
        "../outside.py",
    ):
        with pytest.raises(ImprovementSafetyError):
            await mgr.create_proposal(
                CreateProposalRequest(
                    title="Forbidden target check",
                    problem_description="Attempted restricted path",
                    proposed_modification="Should fail",
                    affected_file=forbidden,
                ),
                user_id="admin-1",
            )

    # Create valid proposal targeting an allowed backend/app module
    proposal = await mgr.create_proposal(
        CreateProposalRequest(
            title="Optimize planner heuristic",
            category="agent_routing",
            problem_description="Observed suboptimal fallback order under medium complexity.",
            evidence={"samples": 4},
            proposed_modification="Prefer higher-reliability analysis agent when research is degraded.",
            affected_file="backend/app/orchestration/planner.py",
            unified_diff="--- a/backend/app/orchestration/planner.py\n+++ b/backend/app/orchestration/planner.py\n# tuned",
            regression_test_code="assert 1 + 1 == 2\nprint('SANDBOX_OK')\n",
        ),
        user_id="admin-1",
    )
    assert proposal.test_status == "not_run"
    assert proposal.approval_status == "pending"
    assert proposal.deployment_status == "not_deployed"

    # Cannot approve or deploy before sandbox validation
    with pytest.raises(ImprovementSafetyError):
        await mgr.approve_proposal(proposal.change_id, decided_by_user_id="admin-1")
    with pytest.raises(ImprovementSafetyError):
        await mgr.deploy_change(proposal.change_id, deployed_by_user_id="admin-1")

    # Validate in isolated sandbox
    validated = await mgr.validate_proposal(proposal.change_id, actor_user_id="admin-1")
    assert validated.test_status == "passed"
    assert validated.validation is not None and validated.validation.sandbox_isolated is True

    # Cannot deploy before admin approval
    with pytest.raises(ImprovementSafetyError):
        await mgr.deploy_change(proposal.change_id, deployed_by_user_id="admin-1")

    approved = await mgr.approve_proposal(proposal.change_id, decided_by_user_id="admin-1", comment="LGTM")
    assert approved.approval_status == "approved"

    deployed = await mgr.deploy_change(proposal.change_id, deployed_by_user_id="admin-1", comment="Rollout")
    assert deployed.deployment_status == "deployed"

    rolled_back = await mgr.rollback_change(proposal.change_id, rolled_back_by_user_id="admin-1", comment="Revert")
    assert rolled_back.deployment_status == "rolled_back"


@pytest.mark.asyncio
async def test_phase7_rest_apis_auth_rbac_and_lifecycle(client: TestClient) -> None:
    member_id = uuid4()
    admin_id = uuid4()
    active_role = {"role": "member", "id": member_id}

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

    # Unauthenticated calls rejected
    assert client.get("/api/v1/autonomy/settings").status_code == 401
    assert client.get("/api/v1/improvements").status_code == 401

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=active_role["id"], role=active_role["role"]
    )

    # Reasoning analyze & plan
    res_analyze = client.post(
        "/api/v1/reasoning/analyze",
        json={"prompt": "Analyze Python service latency and suggest optimizations"},
    )
    assert res_analyze.status_code == 200
    assert res_analyze.json()["analysis"]["task_category"] in ("data_analysis", "coding", "problem_solving")

    res_plan = client.post(
        "/api/v1/reasoning/plan",
        json={"prompt": "Research LangGraph checkpointing and draft an architecture guide"},
    )
    assert res_plan.status_code == 200
    assert len(res_plan.json()["plan"]["subtasks"]) >= 1

    # Member cannot raise max autonomy or trigger admin improvement endpoints
    res_esc = client.patch("/api/v1/autonomy/settings", json={"max_allowed_level": 4})
    assert res_esc.status_code == 403

    res_create_member = client.post(
        "/api/v1/improvements",
        json={
            "title": "Member attempt",
            "problem_description": "Should be forbidden for non-admin",
            "proposed_modification": "Blocked",
        },
    )
    assert res_create_member.status_code == 403

    # Record real failing telemetry & evaluation so admin analyze creates real proposal
    await agent_performance_manager.record_execution("writing", success=False, duration_ms=100.0)
    await agent_performance_manager.record_execution("writing", success=False, duration_ms=120.0)
    await self_evaluation_engine.evaluate(
        task_id="task-eval-1",
        objective="Draft docs",
        output_text="Draft output",
        user_id=str(member_id),
    )

    res_evals = client.get("/api/v1/evaluations")
    assert res_evals.status_code == 200
    assert len(res_evals.json()) == 1
    eval_id = res_evals.json()[0]["evaluation_id"]
    assert client.get(f"/api/v1/evaluations/{eval_id}").status_code == 200

    res_perf = client.get("/api/v1/performance/summary")
    assert res_perf.status_code == 200
    assert res_perf.json()["total_agent_executions"] == 2

    # Switch to admin for improvement analyze -> validate -> approve -> deploy -> rollback
    active_role["role"] = "admin"
    active_role["id"] = admin_id

    res_gen = client.post("/api/v1/improvements/analyze")
    assert res_gen.status_code == 200
    proposals = res_gen.json()
    assert len(proposals) >= 1
    change_id = proposals[0]["change_id"]

    assert client.post(f"/api/v1/improvements/{change_id}/validate").status_code == 200
    assert client.post(f"/api/v1/improvements/{change_id}/approve", json={"comment": "Approved"}).status_code == 200
    res_dep = client.post(f"/api/v1/changes/{change_id}/deploy", json={"comment": "Deployed"})
    assert res_dep.status_code == 200
    assert res_dep.json()["deployment_status"] == "deployed"

    res_rb = client.post(f"/api/v1/changes/{change_id}/rollback", json={"comment": "Rolled back"})
    assert res_rb.status_code == 200
    assert res_rb.json()["deployment_status"] == "rolled_back"
