"""Analytics Dashboard REST API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.platform.analytics import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview", summary="Get aggregated platform analytics")
async def analytics_overview(
    project_id: str | None = Query(default=None),
    agent_slug: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    return await analytics_service.get_overview(
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        project_id=project_id,
        agent_slug=agent_slug,
        date_from=date_from,
        date_to=date_to,
        session=session,
    )


@router.get("/tasks", summary="Get task and workflow analytics")
async def analytics_tasks(
    project_id: str | None = Query(default=None),
    agent_slug: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    current_user=Depends(get_current_user),
) -> dict[str, Any]:
    return await analytics_service.get_task_analytics(
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        project_id=project_id,
        agent_slug=agent_slug,
        date_from=date_from,
        date_to=date_to,
    )


@router.get("/agents", summary="Get agent utilization and reliability analytics")
async def analytics_agents(
    agent_slug: str | None = Query(default=None),
    current_user=Depends(get_current_user),
) -> dict[str, Any]:
    _ = current_user
    return analytics_service.get_agent_analytics(agent_slug=agent_slug)


@router.get("/tools", summary="Get tool execution analytics")
async def analytics_tools(
    current_user=Depends(get_current_user),
) -> dict[str, Any]:
    return analytics_service.get_tool_analytics(
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
    )


@router.get("/usage", summary="Get Cloud AI provider and token usage analytics")
async def analytics_usage(
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _ = current_user
    return await analytics_service.get_usage_analytics(session=session)
