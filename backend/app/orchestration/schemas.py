"""Pydantic v2 schemas for Phase 4 task submission, workflow inspection, and live events."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

TaskExecutionStatus = Literal[
    "pending",
    "running",
    "paused",
    "waiting_approval",
    "waiting_clarification",
    "completed",
    "failed",
    "cancelled",
]


class WorkflowEvent(BaseModel):
    """Real-time orchestration telemetry event emitted to SSE and WebSocket subscribers."""

    event_id: str = Field(default_factory=lambda: str(uuid4()))
    task_id: str
    event_type: str
    stage: str
    agent_slug: str | None = None
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class SubtaskStateSchema(BaseModel):
    """Runtime status and output of a single planned subtask."""

    step_id: str
    title: str
    assigned_agent: str
    instructions: str
    depends_on: list[str] = Field(default_factory=list)
    parallel_group: int = 1
    completion_criteria: str = ""
    status: str = "pending"
    retries: int = 0
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: float | None = None
    summary: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class ApprovalRequestSchema(BaseModel):
    """Pending human-in-the-loop approval or clarification prompt."""

    request_id: str = Field(default_factory=lambda: str(uuid4()))
    kind: Literal["approval", "clarification"] = "approval"
    reason: str
    proposed_actions: list[str] = Field(default_factory=list)
    requested_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    resolved: bool = False
    decision: Literal["approved", "rejected", "clarified"] | None = None
    comment: str | None = None


class TaskCreateRequest(BaseModel):
    """User submission payload to initiate a multi-agent workflow."""

    title: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=100000)
    conversation_id: str | None = None
    priority: int = Field(default=5, ge=1, le=10)
    max_concurrency: int = Field(default=3, ge=1, le=6)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_iterations: int = Field(default=8, ge=2, le=20)
    per_agent_timeout_seconds: float = Field(default=45.0, ge=5.0, le=120.0)
    task_timeout_seconds: float = Field(default=240.0, ge=10.0, le=600.0)
    autonomy_level: int | None = Field(default=None, ge=1, le=4)
    permissions: dict[str, Any] = Field(
        default_factory=lambda: {
            "allow_web_search": True,
            "allow_sandbox_exec": False,
            "allow_memory_read": True,
            "allow_memory_write": False,
            "allow_external_tools": False,
            "require_approval_for_consequential": True,
        }
    )


class ApprovalDecisionRequest(BaseModel):
    """User decision submitted for a paused approval or clarification request."""

    decision: Literal["approved", "rejected", "clarified"]
    comment: str | None = Field(default=None, max_length=8000)


class TaskSummaryResponse(BaseModel):
    """Task list/detail API representation."""

    task_id: str
    title: str
    original_user_request: str
    task_objective: str
    task_complexity: str
    task_category: str
    execution_status: str
    current_stage: str
    assigned_agents: list[str]
    retry_count: int
    iteration_count: int
    approval_request: dict[str, Any] | None = None
    verification_result: dict[str, Any] | None = None
    final_response: str = ""
    error_details: list[dict[str, Any]] = Field(default_factory=list)
    timestamps: dict[str, str] = Field(default_factory=dict)
    autonomy_level: int = 2
    reasoning_stage: str = "created"
    evaluation_result: dict[str, Any] | None = None
    replan_count: int = 0
    resource_usage: dict[str, Any] = Field(default_factory=dict)


class WorkflowDetailResponse(BaseModel):
    """Full LangGraph workflow state, subtasks, agent messages, and results."""

    task_id: str
    user_id: str | None = None
    conversation_id: str | None = None
    correlation_id: str
    original_user_request: str
    task_objective: str
    task_complexity: str
    task_category: str
    execution_status: str
    current_stage: str
    execution_plan: dict[str, Any]
    subtasks: list[dict[str, Any]]
    dependencies: dict[str, list[str]]
    assigned_agents: list[str]
    memory_context: list[dict[str, Any]]
    agent_messages: list[dict[str, Any]]
    agent_results: dict[str, dict[str, Any]]
    verification_result: dict[str, Any] | None = None
    approval_request: dict[str, Any] | None = None
    clarification_needed: str | None = None
    retry_count: int
    max_retries: int
    iteration_count: int
    max_iterations: int
    error_details: list[dict[str, Any]]
    final_response: str
    timestamps: dict[str, str]
    events: list[dict[str, Any]] = Field(default_factory=list)
    autonomy_level: int = 2
    reasoning_stage: str = "created"
    reasoning_analysis: dict[str, Any] = Field(default_factory=dict)
    execution_strategy: dict[str, Any] = Field(default_factory=dict)
    evaluation_result: dict[str, Any] | None = None
    reflection_result: dict[str, Any] | None = None
    failure_incidents: list[dict[str, Any]] = Field(default_factory=list)
    recovery_attempts: list[dict[str, Any]] = Field(default_factory=list)
    replan_count: int = 0
    max_replans: int = 2
    resource_usage: dict[str, Any] = Field(default_factory=dict)
