"""System status and architecture inspection endpoint."""

from fastapi import APIRouter, Query

from app.schemas.system import SystemStatusResponse
from app.services.health_service import get_system_status

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/status", response_model=SystemStatusResponse, summary="Detailed system status")
async def system_status(
    probe_providers: bool = Query(
        default=False,
        description="Actively probe configured Cloud AI provider endpoints.",
    ),
) -> SystemStatusResponse:
    """Return verified infrastructure, security, and Cloud AI configuration status."""
    report = await get_system_status(probe_providers=probe_providers)
    return SystemStatusResponse(**report)
