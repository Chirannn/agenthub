"""Verification coordination invoking the Phase 3 Verification Agent."""

import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_registry import AgentRegistry
from app.orchestration.aggregator import aggregate_agent_results
from app.orchestration.state import WorkflowState


async def verify_workflow_output(
    state: WorkflowState,
    *,
    registry: AgentRegistry,
    cancellation_event: asyncio.Event,
    session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Run VerificationAgent on aggregated results against original requirements."""
    aggregated_text, bundle = aggregate_agent_results(state)
    plan = state.get("execution_plan", {})
    criteria = list(plan.get("overall_completion_criteria", []))
    if not criteria:
        criteria = [state.get("original_user_request", "")]

    # If all subtasks failed, fail deterministically without pretending verification passed
    if bundle["completed_subtasks"] == 0 and bundle["failed_subtasks"] > 0:
        return {
            "verification_status": "FAIL",
            "passed_checks": [],
            "failed_checks": ["All planned subtasks failed or were blocked."],
            "warnings": [],
            "evidence": [],
            "correction_recommendations": ["Retry failed subtasks or inspect provider/tool errors."],
            "deterministic_checks": {"completed_subtasks": 0, "failed_subtasks": bundle["failed_subtasks"]},
        }

    ctx = AgentExecutionContext(
        task_id=state["task_id"],
        conversation_id=state.get("conversation_id"),
        user_id=state.get("user_id"),
        delegation_chain=["manager", "verification"],
        timeout_seconds=float(state.get("per_agent_timeout_seconds", 45.0)),
        cancellation_event=cancellation_event,
    )
    payload = {
        "prompt": f"Verify completeness and factual grounding for: {state.get('original_user_request')}",
        "target_output": {
            "aggregated_summary": aggregated_text,
            "step_outputs": bundle["results_by_step"],
        },
        "requirements": criteria,
        "reference_sources": bundle["collected_sources"],
        "test_results": bundle["test_results"],
    }
    res = await registry.execute_agent("verification", payload, context=ctx, session=session)
    return res.output
