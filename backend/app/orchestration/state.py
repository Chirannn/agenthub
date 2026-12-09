"""Shared LangGraph WorkflowState definition for multi-agent orchestration."""

from typing import Any, TypedDict


class WorkflowState(TypedDict, total=False):
    """Validated shared state passed across LangGraph orchestration nodes."""

    task_id: str
    conversation_id: str | None
    user_id: str | None
    correlation_id: str
    original_user_request: str
    task_objective: str
    task_complexity: str
    task_category: str
    execution_plan: dict[str, Any]
    subtasks: list[dict[str, Any]]
    dependencies: dict[str, list[str]]
    assigned_agents: list[str]
    memory_context: list[dict[str, Any]]
    agent_messages: list[dict[str, Any]]
    agent_results: dict[str, dict[str, Any]]
    aggregated_summary: str
    execution_status: str
    current_stage: str
    verification_result: dict[str, Any] | None
    approval_request: dict[str, Any] | None
    approval_decision: dict[str, Any] | None
    clarification_needed: str | None
    revision_feedback: str | None
    retry_count: int
    max_retries: int
    iteration_count: int
    max_iterations: int
    max_concurrency: int
    per_agent_timeout_seconds: float
    task_timeout_seconds: float
    permissions: dict[str, Any]
    error_details: list[dict[str, Any]]
    final_response: str
    timestamps: dict[str, str]

    # Phase 7 Reasoning, Autonomy, Evaluation & Recovery state
    autonomy_level: int
    reasoning_stage: str
    reasoning_analysis: dict[str, Any]
    execution_strategy: dict[str, Any]
    evaluation_result: dict[str, Any] | None
    reflection_result: dict[str, Any] | None
    failure_incidents: list[dict[str, Any]]
    recovery_attempts: list[dict[str, Any]]
    replan_count: int
    max_replans: int
    resource_usage: dict[str, Any]
