"""In-App Notification Service driven by real platform events and user preferences."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.ws import ws_manager
from app.core.exceptions import AgentHubError, AuthorizationError
from app.models.phase8 import Notification
from app.platform.preferences import user_preferences_service


class NotificationItem(BaseModel):
    notification_id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str
    category: Literal[
        "task",
        "approval",
        "failure",
        "tool",
        "memory",
        "improvement",
        "system",
    ] = "system"
    severity: Literal["info", "success", "warning", "error"] = "info"
    title: str
    message: str
    resource_type: str | None = None
    resource_id: str | None = None
    is_read: bool = False
    read_at: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class NotificationPatchRequest(BaseModel):
    is_read: bool = True


class NotificationService:
    """Stores user-scoped notifications from real events without noisy internal chatter."""

    def __init__(self, max_per_user: int = 200) -> None:
        self._items: dict[str, NotificationItem] = {}
        self.max_per_user = max_per_user

    def reset(self) -> None:
        self._items.clear()

    def _is_enabled_for_user(self, user_id: str, category: str, severity: str) -> bool:
        prefs = user_preferences_service.get_preferences(user_id=user_id).notification_preferences
        if category == "approval":
            return prefs.approval_required
        if category == "failure":
            return prefs.task_failed or prefs.agent_failure
        if category == "task":
            return prefs.task_completed if severity == "success" else prefs.task_failed
        if category == "tool":
            return prefs.tool_issue
        if category == "memory":
            return prefs.memory_event
        if category == "improvement":
            return prefs.improvement_proposal
        return prefs.system_announcement

    async def notify(
        self,
        *,
        user_id: str,
        category: Literal["task", "approval", "failure", "tool", "memory", "improvement", "system"],
        severity: Literal["info", "success", "warning", "error"],
        title: str,
        message: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        session: AsyncSession | None = None,
    ) -> NotificationItem | None:
        if not user_id:
            return None
        if not self._is_enabled_for_user(str(user_id), category, severity):
            return None

        item = NotificationItem(
            user_id=str(user_id),
            category=category,
            severity=severity,
            title=title[:200],
            message=message[:1000],
            resource_type=resource_type,
            resource_id=resource_id,
        )
        self._items[item.notification_id] = item
        await self._persist(item, session=session)
        try:
            await ws_manager.broadcast_json(
                {
                    "event": "notification.created",
                    "timestamp": item.created_at,
                    "data": item.model_dump(),
                }
            )
        except Exception:
            pass
        return item

    def list_for_user(
        self,
        *,
        user_id: str,
        unread_only: bool = False,
        limit: int = 50,
    ) -> list[NotificationItem]:
        items = [n for n in self._items.values() if n.user_id == str(user_id)]
        if unread_only:
            items = [n for n in items if not n.is_read]
        items.sort(key=lambda n: n.created_at, reverse=True)
        return items[:limit]

    def mark_read(
        self,
        notification_id: str,
        *,
        user_id: str,
        is_read: bool = True,
    ) -> NotificationItem:
        item = self._items.get(notification_id)
        if item is None:
            raise AgentHubError("Notification not found.", code="NOTIFICATION_NOT_FOUND", status_code=404)
        if item.user_id != str(user_id):
            raise AuthorizationError("Cannot access another user's notification.")
        item.is_read = is_read
        item.read_at = datetime.now(timezone.utc).isoformat() if is_read else None
        return item

    def mark_all_read(self, *, user_id: str) -> int:
        now_iso = datetime.now(timezone.utc).isoformat()
        updated = 0
        for item in self._items.values():
            if item.user_id == str(user_id) and not item.is_read:
                item.is_read = True
                item.read_at = now_iso
                updated += 1
        return updated

    async def _persist(self, item: NotificationItem, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        try:
            uid = UUID(item.user_id)
            session.add(
                Notification(
                    id=UUID(item.notification_id),
                    user_id=uid,
                    category=item.category,
                    severity=item.severity,
                    title=item.title,
                    message=item.message,
                    resource_type=item.resource_type,
                    resource_id=item.resource_id,
                    is_read=item.is_read,
                )
            )
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


notification_service = NotificationService()
