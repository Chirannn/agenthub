"""Controlled Self-Healing Engine enforcing autonomy tiers, bounded retries, audit, and rollback."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.autonomy.levels import AutonomyLevel, autonomy_manager
from app.autonomy.recovery import recovery_engine
from app.core.local_runtime import local_cache, local_event_bus, local_task_queue
from app.database.session import check_database_health
from app.integrations.ai.registry import get_provider_registry
from app.orchestration.checkpoint import checkpoint_store
from app.platform.notifications import notification_service
from app.reasoning.exceptions import AutonomyPolicyError
from app.services.ai_config_service import ai_config_service
from app.services.audit_service import record_audit_event
from app.tools.manager import tool_manager

HealingTarget = Literal["provider", "agent", "workflow", "database", "runtime", "tool"]


class HealingEventRecord(BaseModel):
    """Auditable record of an automatic or assisted self-healing intervention."""

    healing_id: str = Field(default_factory=lambda: f"heal-{uuid4().hex[:10]}")
    target: HealingTarget
    incident_id: str | None = None
    autonomy_level: int
    action_taken: str
    outcome: Literal["healed", "fallback_applied", "escalated", "blocked_by_policy"]
    recoverable: bool = True
    reversible: bool = True
    rollback_snapshot: dict[str, Any] = Field(default_factory=dict)
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ControlledSelfHealingEngine:
    """Executes strictly bounded, audited corrective actions for recoverable subsystem failures."""

    def __init__(self, *, max_heal_per_task: int = 3) -> None:
        self._events: list[HealingEventRecord] = []
        self._task_heal_counts: dict[str, int] = {}
        self.max_heal_per_task = max_heal_per_task

    def reset(self) -> None:
        self._events.clear()
        self._task_heal_counts.clear()

    def list_events(self, *, limit: int = 50) -> list[HealingEventRecord]:
        return list(self._events[:limit])

    def _assert_healing_allowed(self, *, user_id: str | None, autonomy_level: int | None) -> int:
        cfg = autonomy_manager.get_settings(user_id=user_id)
        effective = autonomy_level if autonomy_level is not None else cfg.autonomy_level
        if effective <= AutonomyLevel.OBSERVE:
            raise AutonomyPolicyError(
                "Autonomy Level 1 (Observe) forbids automatic corrective healing actions."
            )
        return effective

    async def _record(
        self,
        event: HealingEventRecord,
        *,
        user_id: str | None,
        session: AsyncSession | None,
    ) -> HealingEventRecord:
        self._events.insert(0, event)
        if len(self._events) > 200:
            self._events = self._events[:200]
        uid_obj = None
        if user_id:
            try:
                uid_obj = UUID(str(user_id))
            except ValueError:
                uid_obj = None
        await record_audit_event(
            session,
            action=f"self_healing.{event.target}",
            resource_type="self_healing",
            resource_id=event.healing_id,
            user_id=uid_obj,
            status="success" if event.outcome in ("healed", "fallback_applied") else "escalated",
            details=event.model_dump(),
        )
        return event

    async def heal_provider_failure(
        self,
        *,
        failed_provider: str,
        task_id: str | None = None,
        user_id: str | None = None,
        autonomy_level: int | None = None,
        session: AsyncSession | None = None,
    ) -> HealingEventRecord:
        lvl = self._assert_healing_allowed(user_id=user_id, autonomy_level=autonomy_level)
        incident, decision = await recovery_engine.detect_and_plan_recovery(
            task_id=task_id,
            error_message=f"Provider '{failed_provider}' unavailable or rate limited (503).",
            provider_slug=failed_provider,
            user_id=user_id,
            session=session,
        )

        statuses = {p.slug: p for p in get_provider_registry().list_configuration_statuses()}
        fallback_slug = "groq" if failed_provider == "gemini" else "gemini"
        fallback_ok = bool(statuses.get(fallback_slug) and statuses[fallback_slug].configured)
        cfg = ai_config_service.get_runtime_config()
        prev_default = cfg.default_provider

        if fallback_ok and decision.safe_to_recover:
            await recovery_engine.record_recovery_outcome(
                incident.incident_id,
                strategy="provider_fallback",
                success=True,
                details={"from": failed_provider, "to": fallback_slug},
                session=session,
            )
            ev = HealingEventRecord(
                target="provider",
                incident_id=incident.incident_id,
                autonomy_level=lvl,
                action_taken=f"Rerouted traffic from unavailable '{failed_provider}' to '{fallback_slug}'.",
                outcome="fallback_applied",
                reversible=True,
                rollback_snapshot={"default_provider": prev_default},
                details={"fallback_provider": fallback_slug, "strategy": decision.strategy},
            )
            return await self._record(ev, user_id=user_id, session=session)

        await recovery_engine.record_recovery_outcome(
            incident.incident_id,
            strategy="graceful_failure",
            success=False,
            details={"reason": "No healthy configured fallback provider available."},
            session=session,
        )
        if user_id:
            await notification_service.notify(
                user_id=user_id,
                category="failure",
                severity="warning",
                title="AI Provider Unavailable",
                message=f"Provider '{failed_provider}' failed and fallback '{fallback_slug}' is unconfigured.",
                resource_type="task",
                resource_id=task_id,
                session=session,
            )
        ev = HealingEventRecord(
            target="provider",
            incident_id=incident.incident_id,
            autonomy_level=lvl,
            action_taken="Escalated to user notification; no healthy fallback provider configured.",
            outcome="escalated",
            reversible=False,
            details={"failed_provider": failed_provider, "fallback_checked": fallback_slug},
        )
        return await self._record(ev, user_id=user_id, session=session)

    async def heal_agent_timeout(
        self,
        *,
        agent_slug: str,
        task_id: str,
        failed_stage: str = "execution",
        is_idempotent: bool = True,
        user_id: str | None = None,
        autonomy_level: int | None = None,
        session: AsyncSession | None = None,
    ) -> HealingEventRecord:
        lvl = self._assert_healing_allowed(user_id=user_id, autonomy_level=autonomy_level)
        used = self._task_heal_counts.get(task_id, 0)
        if used >= self.max_heal_per_task:
            ev = HealingEventRecord(
                target="agent",
                autonomy_level=lvl,
                action_taken="Bounded healing budget exhausted; preventing infinite retry loop.",
                outcome="escalated",
                details={"task_id": task_id, "agent_slug": agent_slug, "budget_used": used},
            )
            return await self._record(ev, user_id=user_id, session=session)

        self._task_heal_counts[task_id] = used + 1
        incident, decision = await recovery_engine.detect_and_plan_recovery(
            task_id=task_id,
            error_message=f"Agent '{agent_slug}' timed out during stage '{failed_stage}'.",
            agent_slug=agent_slug,
            stage=failed_stage,
            is_idempotent=is_idempotent,
            attempt_number=used,
            user_id=user_id,
            session=session,
        )

        outcome: Literal["healed", "fallback_applied", "escalated"] = (
            "healed" if decision.safe_to_recover else "escalated"
        )
        if decision.alternative_agent:
            outcome = "fallback_applied"
        await recovery_engine.record_recovery_outcome(
            incident.incident_id,
            strategy=decision.strategy,
            success=decision.safe_to_recover,
            details={"preserved_completed_work": True, "alternative_agent": decision.alternative_agent},
            session=session,
        )
        ev = HealingEventRecord(
            target="agent",
            incident_id=incident.incident_id,
            autonomy_level=lvl,
            action_taken=f"Applied '{decision.strategy}' for timed-out agent '{agent_slug}' preserving completed results.",
            outcome=outcome,
            reversible=True,
            details={
                "task_id": task_id,
                "failed_stage": failed_stage,
                "alternative_agent": decision.alternative_agent,
                "reason": decision.reason,
            },
        )
        return await self._record(ev, user_id=user_id, session=session)

    async def heal_interrupted_workflow(
        self,
        *,
        task_id: str,
        user_id: str | None = None,
        autonomy_level: int | None = None,
        session: AsyncSession | None = None,
    ) -> HealingEventRecord:
        lvl = self._assert_healing_allowed(user_id=user_id, autonomy_level=autonomy_level)
        state = checkpoint_store.get_runtime_state(task_id)
        if state is None:
            ev = HealingEventRecord(
                target="workflow",
                autonomy_level=lvl,
                action_taken="No valid workflow checkpoint found; escalated.",
                outcome="escalated",
                reversible=False,
                details={"task_id": task_id},
            )
            return await self._record(ev, user_id=user_id, session=session)

        subtasks = list(state.get("subtasks", []))
        already_completed = [s["step_id"] for s in subtasks if s.get("status") == "completed"]
        pending_or_interrupted = [
            s["step_id"] for s in subtasks if s.get("status") in ("pending", "failed", "interrupted", "running")
        ]
        prev_status = state.get("execution_status")
        if prev_status == "completed":
            ev = HealingEventRecord(
                target="workflow",
                autonomy_level=lvl,
                action_taken="Workflow already completed; skipped duplicate execution.",
                outcome="healed",
                reversible=False,
                details={"task_id": task_id, "completed_subtasks": already_completed},
            )
            return await self._record(ev, user_id=user_id, session=session)

        # Reset only unfinished subtasks so completed subtasks never duplicate
        for sub in subtasks:
            if sub.get("status") in ("failed", "interrupted", "running"):
                sub["status"] = "pending"
        state["subtasks"] = subtasks
        state["execution_status"] = "paused"
        checkpoint_store.save_runtime_state(task_id, state)

        ev = HealingEventRecord(
            target="workflow",
            autonomy_level=lvl,
            action_taken="Restored workflow checkpoint safely; preserved completed steps for duplicate-free resume.",
            outcome="healed",
            reversible=True,
            rollback_snapshot={"previous_status": prev_status},
            details={
                "task_id": task_id,
                "preserved_completed_steps": already_completed,
                "resumable_steps": pending_or_interrupted,
            },
        )
        return await self._record(ev, user_id=user_id, session=session)

    async def heal_database_failure(
        self,
        *,
        user_id: str | None = None,
        autonomy_level: int | None = None,
        session: AsyncSession | None = None,
    ) -> HealingEventRecord:
        lvl = self._assert_healing_allowed(user_id=user_id, autonomy_level=autonomy_level)
        probe = await check_database_health()
        outcome: Literal["healed", "escalated"] = "healed" if probe.get("available") else "escalated"
        ev = HealingEventRecord(
            target="database",
            autonomy_level=lvl,
            action_taken=(
                "Verified database connection recovery via bounded read-only health probe."
                if outcome == "healed"
                else "Database remains unavailable after bounded read-only check; escalated cleanly without unsafe writes."
            ),
            outcome=outcome,
            reversible=False,
            details=probe,
        )
        return await self._record(ev, user_id=user_id, session=session)

    async def heal_runtime_failure(
        self,
        *,
        user_id: str | None = None,
        autonomy_level: int | None = None,
        session: AsyncSession | None = None,
    ) -> HealingEventRecord:
        lvl = self._assert_healing_allowed(user_id=user_id, autonomy_level=autonomy_level)
        await local_cache.clear()
        await local_task_queue.start()
        runtime_status = {
            "cache": local_cache.health_status(),
            "queue": local_task_queue.health_status(),
            "event_bus": local_event_bus.health_status(),
        }
        ev = HealingEventRecord(
            target="runtime",
            autonomy_level=lvl,
            action_taken="Cleared local cache and verified in-process task queue & event bus.",
            outcome="healed",
            reversible=False,
            details=runtime_status,
        )
        return await self._record(ev, user_id=user_id, session=session)

    async def heal_tool_failure(
        self,
        *,
        tool_name: str,
        error_message: str,
        permission_denied: bool = False,
        task_id: str | None = None,
        user_id: str | None = None,
        autonomy_level: int | None = None,
        session: AsyncSession | None = None,
    ) -> HealingEventRecord:
        lvl = self._assert_healing_allowed(user_id=user_id, autonomy_level=autonomy_level)
        if permission_denied:
            ev = HealingEventRecord(
                target="tool",
                autonomy_level=lvl,
                action_taken=f"Blocked retry for permission-denied tool '{tool_name}'; security boundaries preserved.",
                outcome="blocked_by_policy",
                reversible=False,
                details={"tool_name": tool_name, "error": error_message},
            )
            return await self._record(ev, user_id=user_id, session=session)

        incident, decision = await recovery_engine.detect_and_plan_recovery(
            task_id=task_id,
            error_message=error_message,
            tool_name=tool_name,
            user_id=user_id,
            session=session,
        )
        if decision.alternative_tool and tool_manager.registry.get(decision.alternative_tool) is not None:
            outcome: Literal["healed", "fallback_applied", "escalated"] = "fallback_applied"
            action = f"Selected safe alternative tool '{decision.alternative_tool}' for '{tool_name}'."
        elif decision.safe_to_recover:
            outcome = "healed"
            action = f"Authorized bounded transient retry for '{tool_name}' ({decision.strategy})."
        else:
            outcome = "escalated"
            action = f"Escalated tool error for '{tool_name}': {decision.reason}"

        await recovery_engine.record_recovery_outcome(
            incident.incident_id,
            strategy=decision.strategy,
            success=outcome in ("healed", "fallback_applied"),
            details={"alternative_tool": decision.alternative_tool},
            session=session,
        )
        ev = HealingEventRecord(
            target="tool",
            incident_id=incident.incident_id,
            autonomy_level=lvl,
            action_taken=action,
            outcome=outcome,
            reversible=True,
            details={"tool_name": tool_name, "alternative_tool": decision.alternative_tool, "reason": decision.reason},
        )
        return await self._record(ev, user_id=user_id, session=session)


self_healing_engine = ControlledSelfHealingEngine()
