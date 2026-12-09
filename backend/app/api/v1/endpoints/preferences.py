"""User Personalization, Session, and Account Preferences REST API endpoints."""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import bearer_scheme, get_current_user
from app.core.security import hash_password, revoke_token, verify_password
from app.database.session import get_db_session
from app.memory.ingestion import memory_ingestion_engine
from app.memory.summarizer import conversation_summarizer
from app.platform.notifications import notification_service
from app.platform.preferences import (
    ConfirmInferredPreferenceRequest,
    UserPreferencesSchema,
    UserPreferencesUpdateRequest,
    user_preferences_service,
)
from app.platform.projects import project_service
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/users/me", tags=["User Personalization"])


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@router.get("/preferences", response_model=UserPreferencesSchema, summary="Get user preferences")
async def get_my_preferences(
    current_user=Depends(get_current_user),
) -> UserPreferencesSchema:
    """Return explicit preferences and unconfirmed inferred suggestions separately."""
    return user_preferences_service.get_preferences(user_id=str(current_user.id))


@router.patch("/preferences", response_model=UserPreferencesSchema, summary="Update user preferences")
async def update_my_preferences(
    payload: UserPreferencesUpdateRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> UserPreferencesSchema:
    """Persist explicit user personalization settings (theme, density, AI, notifications, accessibility)."""
    return await user_preferences_service.update_preferences(
        payload,
        user_id=str(current_user.id),
        session=session,
    )


@router.post(
    "/preferences/confirm-inferred",
    response_model=UserPreferencesSchema,
    summary="Confirm or dismiss an inferred preference suggestion",
)
async def confirm_inferred_preference(
    payload: ConfirmInferredPreferenceRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> UserPreferencesSchema:
    """Explicitly promote or reject an inferred preference without silent overrides."""
    return await user_preferences_service.confirm_inferred_preference(
        user_id=str(current_user.id),
        key=payload.key,
        accept=payload.accept,
        session=session,
    )


@router.post("/password", summary="Change authenticated user password")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Update password after verifying current credentials."""
    from app.core.exceptions import AuthenticationError

    if not verify_password(payload.current_password, current_user.hashed_password):
        raise AuthenticationError("Current password is incorrect.")
    current_user.hashed_password = hash_password(payload.new_password)
    await session.commit()
    await record_audit_event(
        session,
        action="user.password.changed",
        resource_type="user",
        resource_id=str(current_user.id),
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
    )
    return {"updated": True}


@router.get("/export", summary="Export authenticated user data (GDPR/privacy portability)")
async def export_my_data(
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Export the user's profile (excluding password hashes), preferences, conversations, memories, projects, and notifications."""
    uid = str(current_user.id)
    prefs = user_preferences_service.get_preferences(user_id=uid).model_dump()
    conversations = conversation_summarizer.export_user_conversations(user_id=uid)
    memories = memory_ingestion_engine.export_user_records(uid)
    projects = [
        p.model_dump()
        for p in project_service.list_projects(user_id=uid, include_archived=True)
    ]
    notifications = [n.model_dump() for n in notification_service.list_for_user(user_id=uid, limit=200)]

    await record_audit_event(
        session,
        action="user.data.exported",
        resource_type="user",
        resource_id=uid,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
    )
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": {
            "id": uid,
            "email": current_user.email,
            "username": current_user.username,
            "full_name": current_user.full_name,
            "role": current_user.role,
            "is_active": current_user.is_active,
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        },
        "preferences": prefs,
        "conversations": conversations,
        "memories": memories,
        "projects": projects,
        "notifications": notifications,
    }


@router.delete("", summary="Delete authenticated user account and personal runtime data")
async def delete_my_account(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Remove owned runtime data, revoke the active session token, and deactivate/delete the user record."""
    uid = str(current_user.id)
    deleted_conversations = conversation_summarizer.delete_user_conversations(user_id=uid)
    deleted_memories = memory_ingestion_engine.delete_user_records(uid)
    user_preferences_service._prefs.pop(uid, None)

    for nid in [
        item.notification_id
        for item in notification_service.list_for_user(user_id=uid, limit=500)
    ]:
        notification_service._items.pop(nid, None)

    await record_audit_event(
        session,
        action="user.account.deleted",
        resource_type="user",
        resource_id=uid,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        details={
            "deleted_conversations": deleted_conversations,
            "deleted_memories": deleted_memories,
        },
    )

    try:
        await session.delete(current_user)
        await session.commit()
    except Exception:
        await session.rollback()
        current_user.is_active = False
        await session.commit()

    if credentials and credentials.credentials:
        revoke_token(credentials.credentials)

    return {
        "deleted": True,
        "user_id": uid,
        "deleted_conversations": deleted_conversations,
        "deleted_memories": deleted_memories,
    }
