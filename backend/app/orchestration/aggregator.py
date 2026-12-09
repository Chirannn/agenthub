"""Result aggregation across executed specialist agents."""

from typing import Any

from app.orchestration.state import WorkflowState


def aggregate_agent_results(state: WorkflowState) -> tuple[str, dict[str, Any]]:
    """Combine outputs from completed subtasks into a structured synthesis bundle."""
    subtasks = state.get("subtasks", [])
    agent_results = state.get("agent_results", {})

    sections: list[str] = []
    collected_sources: list[dict[str, str]] = []
    test_results: dict[str, Any] | None = None
    completed_count = 0
    failed_count = 0

    for sub in subtasks:
        step_id = sub["step_id"]
        res = agent_results.get(step_id, {})
        output = res.get("output", {})
        status = sub.get("status", "pending")
        if status == "completed":
            completed_count += 1
            summary = res.get("summary") or sub.get("summary") or ""
            sections.append(f"[{sub['assigned_agent']} | {sub['title']}]: {summary}")
            if isinstance(output.get("citations"), list):
                for c in output["citations"]:
                    if isinstance(c, dict) and c.get("url"):
                        collected_sources.append(c)
            if isinstance(output.get("sandbox_report"), dict):
                test_results = output["sandbox_report"]
        elif status in ("failed", "blocked"):
            failed_count += 1
            sections.append(
                f"[{sub['assigned_agent']} | {sub['title']} - {status.upper()}]: {sub.get('error', 'Failed')}"
            )

    aggregated_text = "\n\n".join(sections) if sections else "No subtask outputs were produced."
    bundle = {
        "completed_subtasks": completed_count,
        "failed_subtasks": failed_count,
        "collected_sources": collected_sources,
        "test_results": test_results,
        "results_by_step": {k: v.get("output", {}) for k, v in agent_results.items()},
    }
    return aggregated_text, bundle
