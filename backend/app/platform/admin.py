"""Enterprise Administration Service protected by strict RBAC checks."""

from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AgentHubError
from app.models.observability import AuditLog
from app.models.user import User
from app.platform.rbac import VALID_ROLES
from app.services.ai_usage_service import ai_usage_service
from app.services.audit_service import record_audit_event
from app.services.health_service import get_system_status


class AdminService:
    """Provides user, role, audit log, health, and usage administration."""

    async def list_users(self, *, session: AsyncSession | None) -> list[dict[str, Any]]:
        if session is None:
            return []
        try:
            res = await session.execute(select(User).order_by(User.created_at.desc()).limit(200))
            rows = res.scalars().all()
            return [
                {
                    "id": str(u.id),
                    "email": u.email,
                    "username": u.username,
                    "full_name": u.full_name,
                    "role": u.role,
                    "is_active": u.is_active,
                    "is_verified": u.is_verified,
                    "created_at": u.created_at.isoformat() if u.created_at else None,
                    "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
                }
                for u in rows
            ]
        except Exception:
            return []

    async def update_user_role(
        self,
        *,
        target_user_id: str,
        new_role: str,
        actor_user_id: str,
        session: AsyncSession | None,
    ) -> dict[str, Any]:
        if new_role not in VALID_ROLES:
            raise AgentHubError(f"Unsupported role '{new_role}'.", status_code=422)
        if session is None:
            raise AgentHubError("Database session unavailable for role updates.", status_code=503)
        try:
            uid = UUID(target_user_id)
        except ValueError as exc:
            raise AgentHubError("Invalid user ID.", status_code=422) from exc

        row = (await session.execute(select(User).where(User.id == uid))).scalar_one_or_none()
        if row is None:
            raise AgentHubError("User not found.", code="USER_NOT_FOUND", status_code=404)
        old_role = row.role
        row.role = new_role
        await session.commit()
        await record_audit_event(
            session,
            action="admin.user.role_updated",
            resource_type="user",
            resource_id=target_user_id,
            user_id=UUID(str(actor_user_id)),
            details={"old_role": old_role, "new_role": new_role},
        )
        return {
            "id": str(row.id),
            "email": row.email,
            "username": row.username,
            "role": row.role,
            "is_active": row.is_active,
        }

    async def get_audit_logs(self, *, session: AsyncSession | None, limit: int = 100) -> list[dict[str, Any]]:
        if session is None:
            return []
        try:
            res = await session.execute(
                select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit)
            )
            rows = res.scalars().all()
            return [
                {
                    "id": str(r.id),
                    "user_id": str(r.user_id) if r.user_id else None,
                    "action": r.action,
                    "resource_type": r.resource_type,
                    "resource_id": r.resource_id,
                    "status": r.status,
                    "details": r.details,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]
        except Exception:
            return []

    async def get_system_health(self, *, probe_providers: bool = False) -> dict[str, Any]:
        return await get_system_status(probe_providers=probe_providers)

    async def get_usage(self, *, session: AsyncSession | None = None) -> dict[str, Any]:
        return await ai_usage_service.get_summary(session=session, limit=100)


admin_service = AdminService()
