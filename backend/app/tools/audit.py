"""Secret-safe execution audit trail for AgentHub tools and integrations."""

from collections import deque
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models.tool import ToolExecutionRecord, ToolRegistry
from app.services.audit_service import record_audit_event
from app.tools.schemas import ToolDescriptor
from app.tools.validation import redact_secrets

logger = get_logger(__name__)


def _parse_uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(str(raw))
    except Exception:
        return None


class AuditManager:
    """Records tool execution history, denials, and integration events safely."""

    def __init__(self, max_history: int = 200) -> None:
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)

    def get_history(self, *, user_id: str | None = None, tool_name: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for entry in self._history:
            if user_id and entry.get("user_id") and entry.get("user_id") != user_id:
                continue
            if tool_name and entry.get("tool") != tool_name:
                continue
            results.append(entry)
            if len(results) >= limit:
                break
        return results

    async def record_execution(
        self,
        *,
        descriptor: ToolDescriptor,
        arguments: dict[str, Any],
        status: str,
        duration_ms: float,
        execution_id: str,
        user_id: str | None = None,
        task_id: str | None = None,
        approval_status: str = "not_required",
        idempotency_key: str | None = None,
        result: dict[str, Any] | None = None,
        error_message: str | None = None,
        session: AsyncSession | None = None,
    ) -> dict[str, Any]:
        safe_args = redact_secrets(arguments)
        safe_result = redact_secrets(result or {})
        safe_error = redact_secrets(error_message) if error_message else None
        now = datetime.now(timezone.utc)

        entry = {
            "execution_id": execution_id,
            "tool": descriptor.name,
            "category": descriptor.category,
            "status": status,
            "approval_status": approval_status,
            "duration_ms": duration_ms,
            "user_id": user_id,
            "task_id": task_id,
            "idempotency_key": idempotency_key,
            "arguments_preview": safe_args,
            "error": safe_error,
            "timestamp": now.isoformat(),
        }
        self._history.appendleft(entry)

        logger.info(
            "Tool execution tool=%s status=%s approval=%s duration_ms=%.2f user=%s",
            descriptor.name,
            status,
            approval_status,
            duration_ms,
            user_id or "system",
        )

        if session is not None:
            try:
                tool_row = (
                    await session.execute(select(ToolRegistry).where(ToolRegistry.name == descriptor.name))
                ).scalar_one_or_none()
                if tool_row is None:
                    tool_row = ToolRegistry(
                        name=descriptor.name,
                        category=descriptor.category,
                        description=descriptor.description,
                        input_schema=descriptor.input_schema,
                        output_schema=descriptor.output_schema,
                        required_permissions=descriptor.required_permissions,
                        capabilities=descriptor.capabilities,
                        integration_name=descriptor.integration_name,
                        is_enabled=descriptor.is_enabled,
                        is_external=descriptor.is_external,
                        requires_approval=descriptor.requires_approval,
                        health_status=descriptor.health_status,
                        version=descriptor.version,
                    )
                    session.add(tool_row)
                    await session.flush()

                rec = ToolExecutionRecord(
                    tool_id=tool_row.id,
                    user_id=_parse_uuid(user_id),
                    task_id=_parse_uuid(task_id),
                    tool_name=descriptor.name,
                    status=status,
                    approval_status=approval_status,
                    idempotency_key=idempotency_key,
                    duration_ms=duration_ms,
                    started_at=now,
                    completed_at=now,
                    arguments_json=safe_args if isinstance(safe_args, dict) else {"value": safe_args},
                    result_json=safe_result if isinstance(safe_result, dict) else {"value": safe_result},
                    error_message=str(safe_error) if safe_error else None,
                )
                session.add(rec)
                await record_audit_event(
                    session,
                    action=f"tool.{status}",
                    resource_type="tool",
                    resource_id=descriptor.name,
                    user_id=_parse_uuid(user_id),
                    status="success" if status == "success" else "failure",
                    details={"execution_id": execution_id, "duration_ms": duration_ms},
                )
            except Exception as exc:
                logger.warning("Skipping DB tool audit persistence (non-fatal in degraded/test mode): %s", exc)

        return entry
