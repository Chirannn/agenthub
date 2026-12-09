"""DAG validation, dependency checks, and dynamic capability-based agent selection."""

from collections import defaultdict, deque
from typing import Any

from app.agents.base.agent_registry import AgentRegistry
from app.orchestration.exceptions import PlanValidationError


def validate_execution_plan(
    plan: dict[str, Any],
    registry: AgentRegistry,
    *,
    max_subtasks: int = 15,
) -> tuple[list[dict[str, Any]], dict[str, list[str]], list[str]]:
    """Validate Planner DAG structure, acyclic ordering, and enabled agent availability."""
    raw_subtasks = plan.get("subtasks")
    if not isinstance(raw_subtasks, list) or not raw_subtasks:
        raise PlanValidationError("Execution plan must contain at least one subtask.")
    if len(raw_subtasks) > max_subtasks:
        raise PlanValidationError(f"Execution plan exceeds maximum of {max_subtasks} subtasks.")

    subtasks: list[dict[str, Any]] = []
    step_ids: set[str] = set()
    dependencies: dict[str, list[str]] = {}
    assigned_agents: list[str] = []

    for idx, item in enumerate(raw_subtasks):
        step_id = str(item.get("step_id") or f"step_{idx + 1}").strip()
        if step_id in step_ids:
            raise PlanValidationError(f"Duplicate subtask step_id '{step_id}'.")
        step_ids.add(step_id)

        agent_slug = str(item.get("assigned_agent") or "").lower().strip()
        agent = registry.get(agent_slug)
        if agent is None:
            raise PlanValidationError(f"Subtask '{step_id}' references unknown agent '{agent_slug}'.")
        if not agent.enabled:
            raise PlanValidationError(f"Subtask '{step_id}' references disabled agent '{agent_slug}'.")
        if agent_slug == "manager":
            raise PlanValidationError("Manager Agent cannot be scheduled as a worker subtask.")

        deps = [str(d).strip() for d in item.get("depends_on", []) if str(d).strip()]
        dependencies[step_id] = deps
        if agent_slug not in assigned_agents:
            assigned_agents.append(agent_slug)

        subtasks.append(
            {
                "step_id": step_id,
                "title": str(item.get("title") or f"Step {idx + 1}"),
                "assigned_agent": agent_slug,
                "instructions": str(item.get("instructions") or item.get("title") or ""),
                "depends_on": deps,
                "parallel_group": int(item.get("parallel_group", 1)),
                "completion_criteria": str(item.get("completion_criteria", "")),
                "status": item.get("status", "pending"),
                "retries": int(item.get("retries", 0)),
                "output": dict(item.get("output", {})),
                "summary": str(item.get("summary", "")),
                "error": item.get("error"),
                "started_at": item.get("started_at"),
                "completed_at": item.get("completed_at"),
                "duration_ms": item.get("duration_ms"),
                "metadata": dict(item.get("metadata", {})) if isinstance(item.get("metadata"), dict) else {},
            }
        )

    # Topological cycle check (Kahn's algorithm)
    in_degree: dict[str, int] = {sid: 0 for sid in step_ids}
    adj: dict[str, list[str]] = defaultdict(list)
    for sid, deps in dependencies.items():
        for dep in deps:
            if dep not in step_ids:
                raise PlanValidationError(f"Subtask '{sid}' depends on missing step '{dep}'.")
            if dep == sid:
                raise PlanValidationError(f"Subtask '{sid}' cannot depend on itself.")
            adj[dep].append(sid)
            in_degree[sid] += 1

    queue = deque([sid for sid, deg in in_degree.items() if deg == 0])
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in adj[cur]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if visited != len(step_ids):
        raise PlanValidationError("Circular dependency detected in execution plan.")

    return subtasks, dependencies, assigned_agents


def select_capable_agents(registry: AgentRegistry, task_category: str, prompt: str) -> list[str]:
    """Dynamically select enabled specialist agents matching registered capabilities."""
    available = {a.descriptor.slug: a for a in registry.list_agents() if a.enabled and a.descriptor.slug != "manager"}
    selected: list[str] = []
    lower_prompt = prompt.lower()

    category_map = {
        "research": ["research", "analysis", "writing"],
        "analysis": ["analysis", "writing"],
        "coding": ["coding"],
        "writing": ["writing"],
        "planning": ["planner"],
        "tooling": ["tools"],
        "memory": ["memory"],
        "verification": ["verification"],
        "multi_agent_workflow": ["research", "analysis", "writing"],
    }
    for slug in category_map.get(task_category, ["research", "analysis"]):
        if slug in available and slug not in selected:
            selected.append(slug)

    keyword_hints = {
        "research": ("research", "search", "find", "sources", "compare"),
        "analysis": ("analyze", "analysis", "compare", "swot", "evaluate", "trade-off"),
        "coding": ("code", "python", "function", "script", "debug", "bug", "test", "implement"),
        "writing": ("write", "report", "document", "summary", "article", "draft"),
        "tools": ("calculate", "csv", "json", "file", "math"),
        "memory": ("remember", "memory", "previous", "history"),
    }
    for slug, keywords in keyword_hints.items():
        if slug in available and slug not in selected and any(k in lower_prompt for k in keywords):
            selected.append(slug)

    if "verification" in available and "verification" not in selected:
        selected.append("verification")

    return selected
