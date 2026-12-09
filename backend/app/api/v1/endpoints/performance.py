"""Agent & Workflow Performance Intelligence REST API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends

from app.api.v1.endpoints.auth import get_current_user
from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine

router = APIRouter(prefix="/performance", tags=["Performance Intelligence"])


@router.get("/agents", summary="List per-agent performance metrics")
async def get_agent_performance(
    current_user=Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return real execution, reliability, duration, and verification pass metrics per agent."""
    _ = current_user
    return agent_performance_manager.list_agent_metrics()


@router.get("/workflows", summary="Get workflow reliability metrics")
async def get_workflow_performance(
    current_user=Depends(get_current_user),
) -> dict[str, Any]:
    """Return real workflow completion, failure, and adaptive replanning telemetry."""
    _ = current_user
    return {
        **agent_performance_manager.get_workflow_metrics(),
        "recovery": recovery_engine.get_statistics(),
    }


@router.get("/summary", summary="Get platform performance and recovery summary")
async def get_performance_summary(
    current_user=Depends(get_current_user),
) -> dict[str, Any]:
    """Return aggregated agent, workflow, and failure-recovery intelligence."""
    _ = current_user
    return {
        **agent_performance_manager.get_summary(),
        "recovery_statistics": recovery_engine.get_statistics(),
        "recent_incidents": [i.model_dump() for i in recovery_engine.list_incidents(limit=10)],
    }
