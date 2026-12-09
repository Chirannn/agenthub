"""Tests for Phase 7 Failure Detection, Bounded Recovery, Autonomy Enforcement, and LangGraph Integration."""

import json
from unittest.mock import MagicMock

import pytest

from app.agents.base.agent_registry import build_default_agent_registry
from app.autonomy.levels import (
    AutonomyLevel,
    AutonomyManager,
    AutonomySettingsUpdateRequest,
)
from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import FailureDetectionRecoveryEngine
from app.integrations.ai.base import AIResponse, TokenUsage
from app.integrations.ai.manager import AIModelManager
from app.orchestration.checkpoint import WorkflowCheckpointStore
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.schemas import ApprovalDecisionRequest, TaskCreateRequest
from app.reasoning.engine import reasoning_engine
from app.reasoning.exceptions import AutonomyPolicyError


@pytest.mark.asyncio
async def test_recovery_strategy_selection_and_non_idempotent_safety() -> None:
    rec = FailureDetectionRecoveryEngine(max_recovery_budget_per_task=2)

    # Non-idempotent external action must NOT be retried blindly
    inc1, dec1 = await rec.detect_and_plan_recovery(
        task_id="t-nonidemp",
        error_message="External API timeout",
        agent_slug="tools",
        tool_name="github_developer",
        is_idempotent=False,
    )
    assert dec1.safe_to_recover is False
    assert dec1.strategy == "graceful_failure"
    assert dec1.escalate is True
    assert inc1.status == "escalated"

    # Provider failure -> Phase 2 provider fallback
    _, dec_prov = await rec.detect_and_plan_recovery(
        task_id="t-prov",
        error_message="429 rate limit exceeded on Gemini provider",
        agent_slug="research",
        provider_slug="gemini",
    )
    assert dec_prov.safe_to_recover is True
    assert dec_prov.strategy == "provider_fallback"

    # Budget exhaustion stops endless recovery loops
    _, dec_b2 = await rec.detect_and_plan_recovery(
        task_id="t-prov",
        error_message="timeout",
        agent_slug="analysis",
    )
    assert dec_b2.safe_to_recover is True
    _, dec_b3 = await rec.detect_and_plan_recovery(
        task_id="t-prov",
        error_message="timeout",
        agent_slug="analysis",
    )
    assert dec_b3.safe_to_recover is False
    assert dec_b3.escalate is True


@pytest.mark.asyncio
async def test_autonomy_levels_and_non_escalation_policy() -> None:
    mgr = AutonomyManager()
    default_cfg = mgr.get_settings(user_id="member-1")
    assert default_cfg.autonomy_level == AutonomyLevel.SUPERVISED

    # Agents cannot modify autonomy
    with pytest.raises(AutonomyPolicyError):
        await mgr.update_settings(
            AutonomySettingsUpdateRequest(autonomy_level=3),
            user_id="member-1",
            actor_role="member",
            initiated_by_agent=True,
        )

    # Non-admin cannot raise max_allowed_level or enable Level 4
    with pytest.raises(AutonomyPolicyError):
        await mgr.update_settings(
            AutonomySettingsUpdateRequest(max_allowed_level=4),
            user_id="member-1",
            actor_role="member",
        )

    # Admin can grant Level 4 cap
    admin_cfg = await mgr.update_settings(
        AutonomySettingsUpdateRequest(max_allowed_level=4, autonomy_level=4),
        user_id="admin-1",
        actor_role="admin",
    )
    assert admin_cfg.autonomy_level == 4


def _make_scripted_engine(handler):
    mock_mm = MagicMock(spec=AIModelManager)
    mock_mm.generate = handler
    registry = build_default_agent_registry(model_manager=mock_mm)
    store = WorkflowCheckpointStore()
    return OrchestrationEngine(registry=registry, store=store), store


@pytest.mark.asyncio
async def test_level1_assisted_requires_pre_execution_approval() -> None:
    async def scripted_llm(request, **kwargs):
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "manager" and "Synthesize" in prompt:
            out = {"task_category": "analysis", "summary": "done", "final_response": "Approved L1 complete", "ready_for_execution": True}
        elif slug == "manager":
            out = {"task_category": "analysis", "summary": "Analyze system", "final_response": "ok", "ready_for_execution": True}
        elif slug == "planner":
            out = {
                "objective": "Analyze system",
                "complexity": "low",
                "subtasks": [
                    {"step_id": "s1", "title": "Analyze", "assigned_agent": "analysis", "instructions": "Analyze", "depends_on": [], "parallel_group": 1, "completion_criteria": "done"}
                ],
            }
        elif slug == "analysis":
            out = {"mode": "comparative", "conclusions": ["OK"], "supporting_evidence": ["ev"], "summary": "Analysis done"}
        elif slug == "verification":
            out = {"verification_status": "PASS", "passed_checks": ["All checks ok"], "failed_checks": []}
        else:
            out = {}
        return AIResponse("gemini", "gemini-test", json.dumps(out), TokenUsage(5, 5, 10), 4.0)

    engine, _ = _make_scripted_engine(scripted_llm)
    state = await engine.create_task(
        TaskCreateRequest(
            title="L1 Assisted Task",
            prompt="Analyze system architecture",
            autonomy_level=1,
            permissions={"require_approval_for_consequential": False},
        ),
        user_id="u-l1",
        run_in_background=False,
    )
    assert state["execution_status"] == "waiting_approval"
    assert "Level 1" in state["approval_request"]["reason"]

    resumed = await engine.submit_approval(
        state["task_id"],
        ApprovalDecisionRequest(decision="approved", comment="Proceed with L1 plan"),
        user_id="u-l1",
        run_in_background=False,
    )
    assert resumed["execution_status"] == "completed"
    assert resumed["evaluation_result"]["evaluation_status"] == "PASS"


@pytest.mark.asyncio
async def test_level3_autonomous_recovery_and_replanning_preserves_completed_work() -> None:
    agent_performance_manager.reset()
    reasoning_engine.reset()
    research_calls = 0

    async def scripted_llm(request, **kwargs):
        nonlocal research_calls
        slug = request.agent_slug
        prompt = request.messages[-1].content
        if slug == "manager" and "Synthesize" in prompt:
            out = {"task_category": "research", "summary": "done", "final_response": "Recovered workflow answer", "ready_for_execution": True}
        elif slug == "manager":
            out = {"task_category": "research", "summary": "Research & analyze", "final_response": "ok", "ready_for_execution": True}
        elif slug == "planner":
            out = {
                "objective": "Two-step research workflow",
                "complexity": "medium",
                "subtasks": [
                    {"step_id": "s1", "title": "Write intro", "assigned_agent": "writing", "instructions": "Draft intro", "depends_on": [], "parallel_group": 1, "completion_criteria": "intro"},
                    {"step_id": "s2", "title": "Research sources", "assigned_agent": "research", "instructions": "Gather sources", "depends_on": ["s1"], "parallel_group": 2, "completion_criteria": "sources"},
                ],
            }
        elif slug == "writing":
            out = {"document_type": "summary", "title": "Intro", "content": "Intro ready", "summary": "Intro completed"}
        elif slug == "research":
            research_calls += 1
            raise RuntimeError("Research agent simulated crash")
        elif slug == "analysis":
            out = {"mode": "comparative", "conclusions": ["Recovered insight"], "supporting_evidence": ["fallback"], "summary": "Recovered via analysis"}
        elif slug == "verification":
            out = {"verification_status": "PASS", "passed_checks": ["Verified recovery"], "failed_checks": []}
        else:
            out = {}
        return AIResponse("gemini", "gemini-test", json.dumps(out), TokenUsage(6, 6, 12), 5.0)

    engine, store = _make_scripted_engine(scripted_llm)
    state = await engine.create_task(
        TaskCreateRequest(
            title="L3 Autonomous Recovery",
            prompt="Write intro and research sources",
            autonomy_level=3,
            max_retries=0,
            permissions={"require_approval_for_consequential": False},
        ),
        user_id="u-l3",
        run_in_background=False,
    )
    assert research_calls >= 1
    assert state["execution_status"] == "completed"
    assert state["subtasks"][0]["status"] == "completed"
    assert state["subtasks"][1]["status"] == "completed"
    assert state["subtasks"][1]["assigned_agent"] == "analysis"
    assert len(state["recovery_attempts"]) >= 1
    assert state["evaluation_result"] is not None
    assert any(e["event_type"] == "recovery.succeeded" for e in store.get_events(state["task_id"]))
