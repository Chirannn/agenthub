"""Conditional LangGraph workflow transition functions."""

from app.orchestration.state import WorkflowState


def route_after_manager(state: WorkflowState) -> str:
    """Route to clarification wait if essential details are missing, otherwise planner."""
    if state.get("execution_status") in ("cancelled", "failed"):
        return "finalize_node"
    if state.get("clarification_needed"):
        return "clarification_gate"
    return "planner_node"


def route_after_plan_validation(state: WorkflowState) -> str:
    """Route to approval gate for consequential actions, finalize on error, else dispatch."""
    if state.get("execution_status") in ("failed", "cancelled"):
        return "finalize_node"
    if state.get("approval_request") and (state.get("approval_decision") or {}).get("decision") != "approved":
        return "approval_gate"
    return "dispatch_node"


def route_after_approval(state: WorkflowState) -> str:
    """Continue to dispatch (or finalize if post-verification) when approved; abort if rejected."""
    decision = (state.get("approval_decision") or {}).get("decision")
    if decision == "approved":
        if state.get("verification_result") is not None:
            return "finalize_node"
        return "dispatch_node"
    return "finalize_node"


def route_after_dispatch(state: WorkflowState) -> str:
    """Route to pause/cancel handler, adaptive replanning, or aggregate results."""
    status = state.get("execution_status")
    if status == "paused":
        return "pause_gate"
    if status == "cancelled":
        return "finalize_node"

    # Level 3+ controlled autonomy supports bounded adaptive replanning on partial failure
    autonomy_level = int(state.get("autonomy_level", 2))
    replan_count = int(state.get("replan_count", 0))
    max_replans = int(state.get("max_replans", 2))
    subtasks = state.get("subtasks", [])
    has_failed = any(s.get("status") in ("failed", "blocked") for s in subtasks)
    if (
        autonomy_level >= 3
        and has_failed
        and replan_count < max_replans
        and int(state.get("iteration_count", 0)) < int(state.get("max_iterations", 8))
    ):
        return "replan_node"
    return "aggregate_node"


def route_after_verification(state: WorkflowState) -> str:
    """Route verification outcome to finalize, human review, or bounded revision."""
    if state.get("execution_status") in ("cancelled", "paused"):
        return "finalize_node"

    ver = state.get("verification_result") or {}
    ver_status = ver.get("verification_status", "PASS")
    retry_count = int(state.get("retry_count", 0))
    max_retries = int(state.get("max_retries", 2))
    iteration_count = int(state.get("iteration_count", 0))
    max_iterations = int(state.get("max_iterations", 8))

    if ver_status in ("PASS", "PASS_WITH_WARNINGS"):
        return "finalize_node"
    if ver_status == "NEEDS_REVIEW":
        return "approval_gate"
    if ver_status == "FAIL" and retry_count < max_retries and iteration_count < max_iterations:
        return "revision_node"
    return "finalize_node"
