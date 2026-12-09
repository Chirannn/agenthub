"""Phase 4 unit tests for DAG plan validation, agent selection, routing, aggregation, and retry bounds."""

import pytest

from app.agents.base.agent_registry import build_default_agent_registry
from app.orchestration.aggregator import aggregate_agent_results
from app.orchestration.exceptions import PlanValidationError
from app.orchestration.planner import select_capable_agents, validate_execution_plan
from app.orchestration.router import (
    route_after_approval,
    route_after_manager,
    route_after_plan_validation,
    route_after_verification,
)


def test_plan_validation_valid_dag_and_cycle_detection():
    registry = build_default_agent_registry()

    valid_plan = {
        "subtasks": [
            {"step_id": "s1", "title": "Research", "assigned_agent": "research", "depends_on": []},
            {"step_id": "s2", "title": "Code", "assigned_agent": "coding", "depends_on": []},
            {"step_id": "s3", "title": "Analyze", "assigned_agent": "analysis", "depends_on": ["s1", "s2"]},
        ]
    }
    subtasks, deps, agents = validate_execution_plan(valid_plan, registry)
    assert len(subtasks) == 3
    assert deps["s3"] == ["s1", "s2"]
    assert set(agents) == {"research", "coding", "analysis"}

    # Cycle detection
    cyclic_plan = {
        "subtasks": [
            {"step_id": "a", "title": "A", "assigned_agent": "research", "depends_on": ["b"]},
            {"step_id": "b", "title": "B", "assigned_agent": "analysis", "depends_on": ["a"]},
        ]
    }
    with pytest.raises(PlanValidationError):
        validate_execution_plan(cyclic_plan, registry)

    # Disabled agent rejected
    registry.set_enabled("coding", False)
    with pytest.raises(PlanValidationError):
        validate_execution_plan(valid_plan, registry)


def test_dynamic_agent_selection_does_not_select_all_nine_blindly():
    registry = build_default_agent_registry()
    selected = select_capable_agents(registry, "coding", "Write a python sorting function")
    assert "coding" in selected
    assert len(selected) < 9


def test_conditional_routing_and_bounded_retries():
    assert route_after_manager({"clarification_needed": "Specify target language"}) == "clarification_gate"
    assert route_after_manager({"execution_status": "running"}) == "planner_node"

    assert route_after_plan_validation({"approval_request": {"reason": "risk"}, "approval_decision": None}) == "approval_gate"
    assert route_after_plan_validation({"approval_request": {"reason": "risk"}, "approval_decision": {"decision": "approved"}}) == "dispatch_node"

    assert route_after_approval({"approval_decision": {"decision": "rejected"}}) == "finalize_node"
    assert route_after_approval({"approval_decision": {"decision": "approved"}, "verification_result": {"verification_status": "NEEDS_REVIEW"}}) == "finalize_node"

    # FAIL triggers revision while under max_retries & max_iterations
    assert route_after_verification({"verification_result": {"verification_status": "FAIL"}, "retry_count": 0, "max_retries": 2, "iteration_count": 1, "max_iterations": 8}) == "revision_node"
    # Exceeding retry bound forces finalize (no infinite loop!)
    assert route_after_verification({"verification_result": {"verification_status": "FAIL"}, "retry_count": 2, "max_retries": 2, "iteration_count": 3, "max_iterations": 8}) == "finalize_node"
    assert route_after_verification({"verification_result": {"verification_status": "NEEDS_REVIEW"}}) == "approval_gate"


def test_result_aggregation_combines_outputs_and_sources():
    state = {
        "subtasks": [
            {"step_id": "s1", "title": "Research", "assigned_agent": "research", "status": "completed"},
            {"step_id": "s2", "title": "Write", "assigned_agent": "writing", "status": "failed", "error": "Timeout"},
        ],
        "agent_results": {
            "s1": {
                "summary": "Found pgvector info",
                "output": {"citations": [{"title": "Doc", "url": "https://example.com", "snippet": "s"}]},
            }
        },
    }
    text, bundle = aggregate_agent_results(state)  # type: ignore[arg-type]
    assert bundle["completed_subtasks"] == 1
    assert bundle["failed_subtasks"] == 1
    assert len(bundle["collected_sources"]) == 1
    assert "Found pgvector info" in text
    assert "FAILED" in text
