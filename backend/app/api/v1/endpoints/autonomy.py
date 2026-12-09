"""Autonomy Settings & Autonomous Task Execution REST API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.autonomy.levels import (
    AutonomySettingsSchema,
    AutonomySettingsUpdateRequest,
    autonomy_manager,
)
from app.autonomy.manager import autonomous_execution_manager
from app.database.session import get_db_session
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/autonomy", tags=["Autonomous Execution"])


@router.get("/settings", response_model=AutonomySettingsSchema, summary="Get user autonomy settings")
async def get_autonomy_settings(
    current_user=Depends(get_current_user),
) -> AutonomySettingsSchema:
    """Return effective autonomy level (1-4) and safety budgets for the current user."""
    return autonomy_manager.get_settings(user_id=str(current_user.id))


@router.patch("/settings", response_model=AutonomySettingsSchema, summary="Update autonomy settings")
async def update_autonomy_settings(
    payload: AutonomySettingsUpdateRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> AutonomySettingsSchema:
    """Update autonomy settings while enforcing role caps and non-escalation policies."""
    return await autonomy_manager.update_settings(
        payload,
        user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "member"),
        initiated_by_agent=False,
        session=session,
    )


@router.get("/tasks/{task_id}", summary="Get autonomous task monitoring state")
async def get_autonomous_task_status(
    task_id: str,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return real-time objective, plan, active/completed/pending subtasks, recovery & evaluation state."""
    return await autonomous_execution_manager.get_task_autonomy_status(
        task_id,
        user_id=str(current_user.id),
        session=session,
    )


@router.post("/tasks/{task_id}/stop", summary="Stop an autonomous task safely")
async def stop_autonomous_task(
    task_id: str,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Cancel an active autonomous workflow and persist cancellation audit."""
    state = await autonomous_execution_manager.stop_task(
        task_id,
        user_id=str(current_user.id),
        session=session,
    )
    await record_audit_event(
        session,
        action="autonomy.task.stopped",
        resource_type="task",
        resource_id=task_id,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
    )
    return {
        "task_id": task_id,
        "execution_status": state.get("execution_status"),
        "current_stage": state.get("current_stage"),
    }
