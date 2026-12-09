"""Multi-Agent Orchestration Task endpoints (create, monitor, SSE events, HITL controls)."""

import asyncio
import json

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_optional_current_user
from app.core.exceptions import AgentHubError
from app.database.session import get_db_session
from app.intelligence.resource_optimizer import resource_optimizer
from app.intelligence.security_monitor import autonomous_security_monitor
from app.orchestration.engine import get_orchestration_engine
from app.orchestration.schemas import (
    ApprovalDecisionRequest,
    TaskCreateRequest,
    TaskSummaryResponse,
    WorkflowDetailResponse,
)
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/tasks", tags=["Orchestration Tasks"])


def _to_summary(state: dict) -> TaskSummaryResponse:
    return TaskSummaryResponse(
        task_id=str(state["task_id"]),
        title=str(state.get("task_objective") or state.get("original_user_request", ""))[:200],
        original_user_request=str(state.get("original_user_request", "")),
        task_objective=str(state.get("task_objective", "")),
        task_complexity=str(state.get("task_complexity", "pending")),
        task_category=str(state.get("task_category", "pending")),
        execution_status=str(state.get("execution_status", "pending")),
        current_stage=str(state.get("current_stage", "created")),
        assigned_agents=list(state.get("assigned_agents", [])),
        retry_count=int(state.get("retry_count", 0)),
        iteration_count=int(state.get("iteration_count", 0)),
        approval_request=state.get("approval_request"),
        verification_result=state.get("verification_result"),
        final_response=str(state.get("final_response", "")),
        error_details=list(state.get("error_details", [])),
        timestamps=dict(state.get("timestamps", {})),
        autonomy_level=int(state.get("autonomy_level", 2)),
        reasoning_stage=str(state.get("reasoning_stage", state.get("current_stage", "created"))),
        evaluation_result=state.get("evaluation_result"),
        replan_count=int(state.get("replan_count", 0)),
        resource_usage=dict(state.get("resource_usage", {})),
    )


def _to_workflow_detail(state: dict, events: list[dict]) -> WorkflowDetailResponse:
    return WorkflowDetailResponse(
        task_id=str(state["task_id"]),
        user_id=state.get("user_id"),
        conversation_id=state.get("conversation_id"),
        correlation_id=str(state.get("correlation_id", "")),
        original_user_request=str(state.get("original_user_request", "")),
        task_objective=str(state.get("task_objective", "")),
        task_complexity=str(state.get("task_complexity", "pending")),
        task_category=str(state.get("task_category", "pending")),
        execution_status=str(state.get("execution_status", "pending")),
        current_stage=str(state.get("current_stage", "created")),
        execution_plan=dict(state.get("execution_plan", {})),
        subtasks=list(state.get("subtasks", [])),
        dependencies=dict(state.get("dependencies", {})),
        assigned_agents=list(state.get("assigned_agents", [])),
        memory_context=list(state.get("memory_context", [])),
        agent_messages=list(state.get("agent_messages", [])),
        agent_results=dict(state.get("agent_results", {})),
        verification_result=state.get("verification_result"),
        approval_request=state.get("approval_request"),
        clarification_needed=state.get("clarification_needed"),
        retry_count=int(state.get("retry_count", 0)),
        max_retries=int(state.get("max_retries", 2)),
        iteration_count=int(state.get("iteration_count", 0)),
        max_iterations=int(state.get("max_iterations", 8)),
        error_details=list(state.get("error_details", [])),
        final_response=str(state.get("final_response", "")),
        timestamps=dict(state.get("timestamps", {})),
        events=events,
        autonomy_level=int(state.get("autonomy_level", 2)),
        reasoning_stage=str(state.get("reasoning_stage", state.get("current_stage", "created"))),
        reasoning_analysis=dict(state.get("reasoning_analysis", {})),
        execution_strategy=dict(state.get("execution_strategy", {})),
        evaluation_result=state.get("evaluation_result"),
        reflection_result=state.get("reflection_result"),
        failure_incidents=list(state.get("failure_incidents", [])),
        recovery_attempts=list(state.get("recovery_attempts", [])),
        replan_count=int(state.get("replan_count", 0)),
        max_replans=int(state.get("max_replans", 2)),
        resource_usage=dict(state.get("resource_usage", {})),
    )


@router.post("", response_model=TaskSummaryResponse, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreateRequest,
    request: Request,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskSummaryResponse:
    """Create and initiate a new multi-agent LangGraph workflow task."""
    allowed, running, cap = resource_optimizer.check_concurrency_allowance()
    if not allowed:
        raise AgentHubError(
            f"Concurrent workflow limit reached ({running}/{cap}); please wait for active tasks to finish.",
            code="CONCURRENCY_LIMIT_REACHED",
            status_code=429,
        )

    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    if autonomous_security_monitor.inspect_prompt_injection(payload.prompt):
        await autonomous_security_monitor.report_incident(
            category="prompt_injection_attempt",
            severity="medium",
            summary="Suspicious instruction-override phrasing detected in submitted task prompt.",
            actor_user_id=user_id,
            source_ip=request.client.host if request.client else None,
            evidence={"prompt_length": len(payload.prompt)},
            session=session,
        )

    state = await engine.create_task(
        payload,
        user_id=user_id,
        session=session,
        run_in_background=True,
    )
    await record_audit_event(
        session,
        action="task.created",
        resource_type="task",
        resource_id=str(state["task_id"]),
        user_id=getattr(current_user, "id", None),
        ip_address=request.client.host if request.client else None,
        details={"title": payload.title},
    )
    return _to_summary(state)  # type: ignore[arg-type]


@router.get("", response_model=list[TaskSummaryResponse])
async def list_tasks(
    current_user=Depends(get_optional_current_user),
) -> list[TaskSummaryResponse]:
    """Return the authenticated user's task history."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    items = await engine.list_tasks(user_id=user_id)
    return [_to_summary(s) for s in items]  # type: ignore[arg-type]


@router.get("/{task_id}", response_model=TaskSummaryResponse)
async def get_task(
    task_id: str,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskSummaryResponse:
    """Return task summary and current execution status."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    state = await engine.get_task(task_id, user_id=user_id, session=session)
    return _to_summary(state)  # type: ignore[arg-type]


@router.get("/{task_id}/workflow", response_model=WorkflowDetailResponse)
async def get_task_workflow(
    task_id: str,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> WorkflowDetailResponse:
    """Return complete LangGraph workflow state, subtasks, agent messages, and results."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    state = await engine.get_task(task_id, user_id=user_id, session=session)
    events = engine.store.get_events(task_id)
    return _to_workflow_detail(state, events)  # type: ignore[arg-type]


@router.get("/{task_id}/events")
async def stream_task_events(
    task_id: str,
    request: Request,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    """Stream real-time workflow telemetry events via Server-Sent Events (SSE)."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    await engine.get_task(task_id, user_id=user_id, session=session)

    async def event_stream():
        try:
            async for evt in engine.subscribe_events(task_id):
                if await request.is_disconnected():
                    break
                yield f"event: {evt['event_type']}\ndata: {json.dumps(evt)}\n\n"
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{task_id}/pause", response_model=TaskSummaryResponse)
async def pause_task(
    task_id: str,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskSummaryResponse:
    """Pause an active task cleanly at the next checkpoint."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    state = await engine.pause_task(task_id, user_id=user_id, session=session)
    return _to_summary(state)  # type: ignore[arg-type]


@router.post("/{task_id}/resume", response_model=TaskSummaryResponse)
async def resume_task(
    task_id: str,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskSummaryResponse:
    """Resume a paused task from its saved LangGraph checkpoint."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    state = await engine.resume_task(task_id, user_id=user_id, session=session, run_in_background=True)
    return _to_summary(state)  # type: ignore[arg-type]


@router.post("/{task_id}/cancel", response_model=TaskSummaryResponse)
async def cancel_task(
    task_id: str,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskSummaryResponse:
    """Cancel a running or paused task."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    state = await engine.cancel_task(task_id, user_id=user_id, session=session)
    return _to_summary(state)  # type: ignore[arg-type]


@router.post("/{task_id}/approval", response_model=TaskSummaryResponse)
async def submit_task_approval(
    task_id: str,
    payload: ApprovalDecisionRequest,
    request: Request,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> TaskSummaryResponse:
    """Approve, reject, or clarify a paused human-in-the-loop gate."""
    engine = get_orchestration_engine()
    user_id = str(getattr(current_user, "id", "")) or None
    state = await engine.submit_approval(
        task_id,
        payload,
        user_id=user_id,
        session=session,
        run_in_background=True,
    )
    await record_audit_event(
        session,
        action="task.approval.submitted",
        resource_type="task",
        resource_id=task_id,
        user_id=getattr(current_user, "id", None),
        ip_address=request.client.host if request.client else None,
        details=payload.model_dump(),
    )
    return _to_summary(state)  # type: ignore[arg-type]
