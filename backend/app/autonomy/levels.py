"""Configurable Autonomy Levels (1-4) and security boundary enforcement."""

from enum import IntEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase7 import AutonomyConfiguration
from app.platform.rbac import is_admin_role
from app.reasoning.exceptions import AutonomyPolicyError
from app.services.audit_service import record_audit_event


class AutonomyLevel(IntEnum):
    """Graduated AgentHub autonomy tiers (defaults to Level 2 Assisted Recovery / Supervised)."""

    OBSERVE = 1
    ASSISTED_RECOVERY = 2
    CONTROLLED_AUTONOMY = 3
    SUPERVISED_EVOLUTION = 4
    # Backward-compatible aliases from Phase 7
    ASSISTED = 1
    SUPERVISED = 2
    CONTROLLED_AUTONOMOUS = 3
    RESTRICTED_SELF_IMPROVEMENT = 4


AUTONOMY_LEVEL_DESCRIPTIONS: dict[int, str] = {
    1: "Level 1 - Observe: Monitors system health, detects failures, and generates reports with zero automatic corrective actions.",
    2: "Level 2 - Assisted Recovery: Executes approved safe retries, reconnects recoverable services, and restores valid checkpoints; asks before consequential changes.",
    3: "Level 3 - Controlled Autonomy: Executes allowlisted recovery actions, optimizes approved configs, and runs isolated experiments; requires approval for code/policy changes.",
    4: "Level 4 - Supervised Evolution: Continuously evaluates improvements, generates patches, tests in isolation, and prepares deployment proposals requiring human approval.",
}


class AutonomySettingsSchema(BaseModel):
    """Public/admin view of effective autonomy settings."""

    autonomy_level: int = Field(default=2, ge=1, le=4)
    max_allowed_level: int = Field(default=3, ge=1, le=4)
    max_iterations: int = Field(default=8, ge=1, le=20)
    max_retries: int = Field(default=2, ge=0, le=5)
    execution_budget_tokens: int = Field(default=25000, ge=500, le=500000)
    require_approval_for_external: bool = True
    description: str = AUTONOMY_LEVEL_DESCRIPTIONS[2]


class AutonomySettingsUpdateRequest(BaseModel):
    """Update payload for PATCH /api/v1/autonomy/settings."""

    autonomy_level: int | None = Field(default=None, ge=1, le=4)
    max_allowed_level: int | None = Field(default=None, ge=1, le=4)
    max_iterations: int | None = Field(default=None, ge=1, le=20)
    max_retries: int | None = Field(default=None, ge=0, le=5)
    execution_budget_tokens: int | None = Field(default=None, ge=500, le=500000)
    require_approval_for_external: bool | None = None


class AutonomyManager:
    """Enforces user/admin autonomy boundaries and blocks self-escalation."""

    def __init__(self) -> None:
        self._global_max_level: int = AutonomyLevel.CONTROLLED_AUTONOMOUS
        self._user_settings: dict[str, AutonomySettingsSchema] = {}

    def reset(self) -> None:
        self._global_max_level = AutonomyLevel.CONTROLLED_AUTONOMOUS
        self._user_settings.clear()

    def get_settings(self, *, user_id: str | None = None) -> AutonomySettingsSchema:
        key = str(user_id) if user_id else "__default__"
        cfg = self._user_settings.get(key)
        if cfg is None:
            cfg = AutonomySettingsSchema(
                autonomy_level=AutonomyLevel.SUPERVISED,
                max_allowed_level=self._global_max_level,
            )
            self._user_settings[key] = cfg
        return cfg

    async def update_settings(
        self,
        payload: AutonomySettingsUpdateRequest,
        *,
        user_id: str | None,
        actor_role: str = "member",
        initiated_by_agent: bool = False,
        session: AsyncSession | None = None,
    ) -> AutonomySettingsSchema:
        """Update autonomy settings with strict anti-escalation and admin checks."""
        if initiated_by_agent:
            raise AutonomyPolicyError("Agents are strictly forbidden from modifying autonomy levels.")

        current = self.get_settings(user_id=user_id).model_copy()

        # Only admins may raise max_allowed_level, grant Level 4, or relax external approval
        if payload.max_allowed_level is not None and payload.max_allowed_level != current.max_allowed_level:
            if not is_admin_role(actor_role):
                raise AutonomyPolicyError("Only administrators can modify maximum allowed autonomy level.")
            current.max_allowed_level = payload.max_allowed_level
            self._global_max_level = max(self._global_max_level, payload.max_allowed_level)

        if payload.require_approval_for_external is not None and not payload.require_approval_for_external:
            if not is_admin_role(actor_role):
                raise AutonomyPolicyError("Only administrators can relax external action approval gates.")
            current.require_approval_for_external = False
        elif payload.require_approval_for_external is True:
            current.require_approval_for_external = True

        if payload.autonomy_level is not None:
            if payload.autonomy_level > current.max_allowed_level:
                raise AutonomyPolicyError(
                    f"Requested autonomy level {payload.autonomy_level} exceeds allowed cap {current.max_allowed_level}."
                )
            if payload.autonomy_level == AutonomyLevel.SUPERVISED_EVOLUTION and not is_admin_role(actor_role):
                raise AutonomyPolicyError("Level 4 (Supervised Evolution) requires administrator role.")
            current.autonomy_level = payload.autonomy_level

        if payload.max_iterations is not None:
            current.max_iterations = payload.max_iterations
        if payload.max_retries is not None:
            current.max_retries = payload.max_retries
        if payload.execution_budget_tokens is not None:
            current.execution_budget_tokens = payload.execution_budget_tokens

        current.description = AUTONOMY_LEVEL_DESCRIPTIONS[current.autonomy_level]
        key = str(user_id) if user_id else "__default__"
        self._user_settings[key] = current

        await self._persist(current, user_id=user_id, session=session)
        user_uuid = None
        if user_id:
            try:
                user_uuid = UUID(str(user_id))
            except ValueError:
                user_uuid = None
        await record_audit_event(
            session,
            action="autonomy.settings.updated",
            resource_type="autonomy_configuration",
            resource_id=key,
            user_id=user_uuid,
            details=current.model_dump(),
        )
        return current

    @staticmethod
    def requires_pre_execution_approval(level: int) -> bool:
        return int(level) <= AutonomyLevel.ASSISTED

    @staticmethod
    def requires_consequential_approval(level: int, settings: AutonomySettingsSchema) -> bool:
        # Level 2+ still enforces approval on consequential actions unless explicitly admin-overridden
        if int(level) <= AutonomyLevel.SUPERVISED:
            return True
        return settings.require_approval_for_external

    async def _persist(
        self,
        settings: AutonomySettingsSchema,
        *,
        user_id: str | None,
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            user_uuid = None
            if user_id:
                try:
                    user_uuid = UUID(str(user_id))
                except ValueError:
                    user_uuid = None
            stmt = select(AutonomyConfiguration).where(AutonomyConfiguration.user_id == user_uuid)
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is None:
                row = AutonomyConfiguration(user_id=user_uuid)
                session.add(row)
            row.autonomy_level = settings.autonomy_level
            row.max_allowed_level = settings.max_allowed_level
            row.max_iterations = settings.max_iterations
            row.max_retries = settings.max_retries
            row.execution_budget_tokens = settings.execution_budget_tokens
            row.require_approval_for_external = settings.require_approval_for_external
            row.updated_by_user_id = user_uuid
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


autonomy_manager = AutonomyManager()
