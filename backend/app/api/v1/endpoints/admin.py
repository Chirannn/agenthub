"""Enterprise Administration REST API endpoints (strictly admin-authorized)."""

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import require_roles
from app.autonomy.self_diagnosis import self_diagnostic_engine
from app.database.session import get_db_session
from app.platform.admin import admin_service
from app.platform.metrics import api_metrics
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/admin", tags=["Administration"])


class RoleUpdateRequest(BaseModel):
    role: str


@router.get("/users", summary="List platform users (admin only)")
async def admin_list_users(
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    _ = current_user
    return await admin_service.list_users(session=session)


@router.patch("/users/{user_id}/role", summary="Update user platform role (super admin only)")
async def admin_update_user_role(
    user_id: str,
    payload: RoleUpdateRequest,
    current_user=Depends(require_roles("admin", "super_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    return await admin_service.update_user_role(
        target_user_id=user_id,
        new_role=payload.role,
        actor_user_id=str(current_user.id),
        session=session,
    )


@router.get("/system/health", summary="Get detailed system & provider health (admin only)")
async def admin_system_health(
    probe_providers: bool = Query(default=False),
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
) -> dict[str, Any]:
    _ = current_user
    return await admin_service.get_system_health(probe_providers=probe_providers)


@router.get("/audit-logs", summary="Get platform security audit logs (admin only)")
async def admin_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, Any]]:
    _ = current_user
    return await admin_service.get_audit_logs(session=session, limit=limit)


@router.get("/usage", summary="Get platform AI usage & cost telemetry (admin only)")
async def admin_usage(
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    _ = current_user
    return await admin_service.get_usage(session=session)


@router.get("/metrics", summary="Get live API latency, throughput, and error metrics (admin only)")
async def admin_metrics(
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
) -> dict[str, Any]:
    _ = current_user
    return api_metrics.snapshot()


class RemediateRequest(BaseModel):
    action: str


@router.get("/self-diagnosis", summary="Run controlled subsystem self-diagnosis (admin only)")
async def admin_self_diagnosis(
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
) -> dict[str, Any]:
    _ = current_user
    report = await self_diagnostic_engine.run_diagnosis()
    return report.model_dump()


@router.post("/self-diagnosis/remediate", summary="Execute bounded safe non-code remediation (admin only)")
async def admin_self_remediate(
    payload: RemediateRequest,
    request: Request,
    current_user=Depends(require_roles("admin", "super_admin", "org_admin")),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    result = await self_diagnostic_engine.apply_safe_remediation(payload.action)
    await record_audit_event(
        session,
        action="admin.self_diagnosis.remediate",
        resource_type="system",
        resource_id=payload.action,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        status="success" if result.get("executed") else "rejected",
        details=result,
    )
    return result
