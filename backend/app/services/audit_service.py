"""Audit logging foundation persisting security events with safe fallback."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.database.session import is_db_recently_unavailable, mark_db_unavailable
from app.models.observability import AuditLog

logger = get_logger("agenthub.audit")


async def record_audit_event(
    session: AsyncSession | None,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    user_id: UUID | None = None,
    ip_address: str | None = None,
    status: str = "success",
    details: dict | None = None,
) -> None:
    """Persist an audit log record, falling back to structured logs on DB failure."""
    payload = details or {}
    logger.info(
        "Audit event action=%s resource=%s:%s status=%s",
        action,
        resource_type,
        resource_id or "-",
        status,
    )
    if session is None or (isinstance(session, AsyncSession) and is_db_recently_unavailable()):
        return

    try:
        entry = AuditLog(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            status=status,
            details=payload,
        )
        session.add(entry)
        await session.commit()
    except Exception as exc:
        if isinstance(session, AsyncSession):
            mark_db_unavailable()
            if session.in_transaction():
                await session.rollback()
        logger.warning("Failed to persist audit log to database: %s", exc)
