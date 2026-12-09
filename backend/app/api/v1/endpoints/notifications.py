"""In-App Notification REST API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.v1.endpoints.auth import get_current_user
from app.platform.notifications import (
    NotificationItem,
    NotificationPatchRequest,
    notification_service,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=list[NotificationItem], summary="List user notifications")
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
) -> list[NotificationItem]:
    """Return notifications owned by the authenticated user."""
    return notification_service.list_for_user(
        user_id=str(current_user.id),
        unread_only=unread_only,
        limit=limit,
    )


@router.patch("/{notification_id}", response_model=NotificationItem, summary="Update notification read state")
async def patch_notification(
    notification_id: str,
    payload: NotificationPatchRequest,
    current_user=Depends(get_current_user),
) -> NotificationItem:
    """Mark a single owned notification as read or unread."""
    return notification_service.mark_read(
        notification_id,
        user_id=str(current_user.id),
        is_read=payload.is_read,
    )


@router.post("/read-all", summary="Mark all user notifications as read")
async def mark_all_notifications_read(
    current_user=Depends(get_current_user),
) -> dict[str, Any]:
    """Mark all unread notifications owned by the user as read."""
    count = notification_service.mark_all_read(user_id=str(current_user.id))
    return {"marked_read": count}
