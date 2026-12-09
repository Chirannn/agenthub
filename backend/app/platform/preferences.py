"""User Personalization Service keeping explicit settings separate from inferred preferences."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase8 import UserPreference
from app.services.audit_service import record_audit_event


class NotificationPreferenceSettings(BaseModel):
    task_completed: bool = True
    task_failed: bool = True
    approval_required: bool = True
    agent_failure: bool = True
    tool_issue: bool = True
    memory_event: bool = False
    improvement_proposal: bool = True
    system_announcement: bool = True


class AccessibilityPreferenceSettings(BaseModel):
    reduced_motion: bool = False
    high_contrast: bool = False
    keyboard_shortcuts: bool = True


class InferredPreferenceItem(BaseModel):
    key: str
    value: Any
    confidence: float = Field(ge=0.0, le=1.0)
    source: str = "memory_pattern"
    confirmed: bool = False


class UserPreferencesSchema(BaseModel):
    user_id: str
    theme: Literal["light", "dark", "system"] = "dark"
    language: str = "en"
    timezone: str = "UTC"
    interface_density: Literal["comfortable", "compact"] = "comfortable"
    default_workspace: str = "workspace"
    preferred_response_format: Literal["concise", "structured", "detailed"] = "structured"
    preferred_provider: str | None = None
    default_model: str | None = None
    notification_preferences: NotificationPreferenceSettings = Field(default_factory=NotificationPreferenceSettings)
    accessibility_preferences: AccessibilityPreferenceSettings = Field(default_factory=AccessibilityPreferenceSettings)
    inferred_preferences: list[InferredPreferenceItem] = Field(default_factory=list)
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class UserPreferencesUpdateRequest(BaseModel):
    theme: Literal["light", "dark", "system"] | None = None
    language: str | None = Field(default=None, min_length=2, max_length=16)
    timezone: str | None = Field(default=None, min_length=2, max_length=64)
    interface_density: Literal["comfortable", "compact"] | None = None
    default_workspace: str | None = Field(default=None, min_length=2, max_length=64)
    preferred_response_format: Literal["concise", "structured", "detailed"] | None = None
    preferred_provider: str | None = Field(default=None, max_length=64)
    default_model: str | None = Field(default=None, max_length=128)
    notification_preferences: NotificationPreferenceSettings | None = None
    accessibility_preferences: AccessibilityPreferenceSettings | None = None


class ConfirmInferredPreferenceRequest(BaseModel):
    key: str
    accept: bool = True


class UserPreferencesService:
    """Manages explicit settings cleanly separated from inferred preference suggestions."""

    def __init__(self) -> None:
        self._prefs: dict[str, UserPreferencesSchema] = {}

    def reset(self) -> None:
        self._prefs.clear()

    def get_preferences(self, *, user_id: str) -> UserPreferencesSchema:
        uid = str(user_id)
        if uid not in self._prefs:
            self._prefs[uid] = UserPreferencesSchema(user_id=uid)
        return self._prefs[uid]

    def record_inferred_preference(
        self,
        *,
        user_id: str,
        key: str,
        value: Any,
        confidence: float = 0.7,
        source: str = "memory_pattern",
    ) -> UserPreferencesSchema:
        """Store an inferred preference suggestion WITHOUT altering confirmed explicit settings."""
        prefs = self.get_preferences(user_id=user_id)
        updated = [item for item in prefs.inferred_preferences if item.key != key]
        updated.append(
            InferredPreferenceItem(
                key=key,
                value=value,
                confidence=confidence,
                source=source,
                confirmed=False,
            )
        )
        prefs.inferred_preferences = updated
        prefs.updated_at = datetime.now(timezone.utc).isoformat()
        return prefs

    async def confirm_inferred_preference(
        self,
        *,
        user_id: str,
        key: str,
        accept: bool,
        session: AsyncSession | None = None,
    ) -> UserPreferencesSchema:
        prefs = self.get_preferences(user_id=user_id)
        match = next((item for item in prefs.inferred_preferences if item.key == key), None)
        if match is not None and accept:
            if hasattr(prefs, key):
                setattr(prefs, key, match.value)
        prefs.inferred_preferences = [item for item in prefs.inferred_preferences if item.key != key]
        prefs.updated_at = datetime.now(timezone.utc).isoformat()
        await self._persist(prefs, session=session)
        return prefs

    async def update_preferences(
        self,
        payload: UserPreferencesUpdateRequest,
        *,
        user_id: str,
        session: AsyncSession | None = None,
    ) -> UserPreferencesSchema:
        prefs = self.get_preferences(user_id=user_id).model_copy(deep=True)
        for field_name in (
            "theme",
            "language",
            "timezone",
            "interface_density",
            "default_workspace",
            "preferred_response_format",
            "preferred_provider",
            "default_model",
            "notification_preferences",
            "accessibility_preferences",
        ):
            val = getattr(payload, field_name)
            if val is not None:
                setattr(prefs, field_name, val)
        prefs.updated_at = datetime.now(timezone.utc).isoformat()
        self._prefs[str(user_id)] = prefs
        await self._persist(prefs, session=session)
        await record_audit_event(
            session,
            action="user.preferences.updated",
            resource_type="user_preferences",
            resource_id=str(user_id),
            user_id=self._to_uuid(user_id),
            details={"theme": prefs.theme, "density": prefs.interface_density},
        )
        return prefs

    @staticmethod
    def _to_uuid(val: str) -> UUID | None:
        try:
            return UUID(str(val))
        except ValueError:
            return None

    async def _persist(self, prefs: UserPreferencesSchema, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        uid = self._to_uuid(prefs.user_id)
        if uid is None:
            return
        try:
            row = (
                await session.execute(select(UserPreference).where(UserPreference.user_id == uid))
            ).scalar_one_or_none()
            if row is None:
                row = UserPreference(user_id=uid)
                session.add(row)
            row.theme = prefs.theme
            row.language = prefs.language
            row.timezone = prefs.timezone
            row.interface_density = prefs.interface_density
            row.default_workspace = prefs.default_workspace
            row.preferred_response_format = prefs.preferred_response_format
            row.preferred_provider = prefs.preferred_provider
            row.default_model = prefs.default_model
            row.notification_preferences = prefs.notification_preferences.model_dump()
            row.accessibility_preferences = prefs.accessibility_preferences.model_dump()
            row.inferred_preferences = {"items": [i.model_dump() for i in prefs.inferred_preferences]}
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


user_preferences_service = UserPreferencesService()
