"""Failure Detection and Bounded Autonomous Recovery Engine."""

from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase7 import FailureIncident, RecoveryAttempt

FailureType = Literal[
    "agent_execution_failure",
    "invalid_agent_response",
    "provider_failure",
    "tool_failure",
    "workflow_deadlock",
    "database_connectivity",
    "redis_failure",
    "timeout",
    "invalid_dependency",
    "verification_failure",
]

RecoveryStrategy = Literal[
    "retry",
    "provider_fallback",
    "alternative_agent",
    "alternative_tool",
    "replanning",
    "task_resumption",
    "graceful_failure",
]


class IncidentRecord(BaseModel):
    """Diagnostic record for a detected system or execution failure."""

    incident_id: str = Field(default_factory=lambda: str(uuid4()))
    task_id: str | None = None
    user_id: str | None = None
    agent_slug: str | None = None
    tool_name: str | None = None
    provider_slug: str | None = None
    failure_type: FailureType
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    recoverable: bool = True
    is_idempotent: bool = True
    external_cause: bool = False
    status: Literal["detected", "recovering", "recovered", "escalated", "failed"] = "detected"
    error_message: str
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class RecoveryPlanDecision(BaseModel):
    """Selected bounded recovery strategy for a detected failure."""

    incident_id: str
    failure_type: FailureType
    safe_to_recover: bool
    strategy: RecoveryStrategy
    reason: str
    alternative_agent: str | None = None
    alternative_tool: str | None = None
    escalate: bool = False


class FailureDetectionRecoveryEngine:
    """Detects failures, classifies safety, and executes bounded recovery without endless loops."""

    _ALTERNATIVE_AGENTS: dict[str, str] = {
        "research": "analysis",
        "tools": "research",
        "coding": "analysis",
        "writing": "analysis",
    }

    _ALTERNATIVE_TOOLS: dict[str, str] = {
        "web_search": "browser_navigate",
        "pdf_extract": "document_processing",
        "file_processing": "document_processing",
    }

    def __init__(self, *, max_recovery_budget_per_task: int = 4) -> None:
        self.max_recovery_budget_per_task = max_recovery_budget_per_task
        self._incidents: dict[str, IncidentRecord] = {}
        self._task_recovery_counts: dict[str, int] = {}

    def reset(self) -> None:
        self._incidents.clear()
        self._task_recovery_counts.clear()

    def classify_failure(
        self,
        error_message: str,
        *,
        agent_slug: str | None = None,
        tool_name: str | None = None,
        provider_slug: str | None = None,
        stage: str = "execution",
    ) -> tuple[FailureType, bool, bool]:
        """Return (failure_type, recoverable, external_cause)."""
        msg = error_message.lower()
        if "timeout" in msg or "timed out" in msg:
            return "timeout", True, bool(provider_slug)
        if "provider" in msg or "rate limit" in msg or "429" in msg or "502" in msg or "503" in msg:
            return "provider_failure", True, True
        if "redis" in msg:
            return "redis_failure", True, True
        if "database" in msg or "postgres" in msg or "psycopg" in msg:
            return "database_connectivity", False, True
        if "deadlock" in msg or "blocked" in msg:
            return "workflow_deadlock", True, False
        if "dependency" in msg or "cycle" in msg:
            return "invalid_dependency", True, False
        if "validation" in msg or "json" in msg or "schema" in msg:
            return "invalid_agent_response", True, False
        if tool_name or "tool" in msg:
            return "tool_failure", True, "external" in msg or "github" in msg or "mcp" in msg
        if stage == "verification":
            return "verification_failure", True, False
        return "agent_execution_failure", True, False

    async def detect_and_plan_recovery(
        self,
        *,
        task_id: str | None,
        error_message: str,
        agent_slug: str | None = None,
        tool_name: str | None = None,
        provider_slug: str | None = None,
        stage: str = "execution",
        is_idempotent: bool = True,
        attempt_number: int = 0,
        max_retries: int = 2,
        user_id: str | None = None,
        diagnostics: dict[str, Any] | None = None,
        session: AsyncSession | None = None,
    ) -> tuple[IncidentRecord, RecoveryPlanDecision]:
        failure_type, recoverable, external_cause = self.classify_failure(
            error_message,
            agent_slug=agent_slug,
            tool_name=tool_name,
            provider_slug=provider_slug,
            stage=stage,
        )

        # Never retry non-idempotent external actions blindly
        if not is_idempotent and failure_type in ("tool_failure", "agent_execution_failure", "timeout"):
            recoverable = False

        task_key = task_id or "__global__"
        used_budget = self._task_recovery_counts.get(task_key, 0)
        budget_exhausted = used_budget >= self.max_recovery_budget_per_task

        incident = IncidentRecord(
            task_id=task_id,
            user_id=user_id,
            agent_slug=agent_slug,
            tool_name=tool_name,
            provider_slug=provider_slug,
            failure_type=failure_type,
            severity="high" if not recoverable else "medium",
            recoverable=recoverable and not budget_exhausted,
            is_idempotent=is_idempotent,
            external_cause=external_cause,
            status="detected",
            error_message=error_message[:1000],
            diagnostics=diagnostics or {},
        )
        self._incidents[incident.incident_id] = incident

        decision = self._select_strategy(
            incident=incident,
            attempt_number=attempt_number,
            max_retries=max_retries,
            budget_exhausted=budget_exhausted,
        )
        if decision.safe_to_recover:
            self._task_recovery_counts[task_key] = used_budget + 1
            incident.status = "recovering"
        else:
            incident.status = "escalated"

        await self._persist_incident(incident, session=session)
        return incident, decision

    def _select_strategy(
        self,
        *,
        incident: IncidentRecord,
        attempt_number: int,
        max_retries: int,
        budget_exhausted: bool,
    ) -> RecoveryPlanDecision:
        if budget_exhausted:
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=False,
                strategy="graceful_failure",
                reason="Task recovery budget exhausted; escalating to prevent recovery loops.",
                escalate=True,
            )

        if not incident.is_idempotent:
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=False,
                strategy="graceful_failure",
                reason="Non-idempotent action cannot be retried automatically without duplicate side-effect risk.",
                escalate=True,
            )

        if incident.failure_type == "database_connectivity":
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=False,
                strategy="graceful_failure",
                reason="Critical database connectivity outage cannot be resolved by agent retries.",
                escalate=True,
            )

        if incident.failure_type == "provider_failure":
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=True,
                strategy="provider_fallback",
                reason="Invoke Phase 2 AIModelManager provider fallback (Gemini <-> Groq).",
            )

        if incident.failure_type == "tool_failure" and incident.tool_name in self._ALTERNATIVE_TOOLS:
            alt_tool = self._ALTERNATIVE_TOOLS[incident.tool_name]
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=True,
                strategy="alternative_tool",
                alternative_tool=alt_tool,
                reason=f"Switch from failing tool '{incident.tool_name}' to '{alt_tool}'.",
            )

        if incident.failure_type in ("invalid_dependency", "workflow_deadlock", "verification_failure"):
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=True,
                strategy="replanning",
                reason=f"Trigger adaptive replanning for {incident.failure_type}.",
            )

        if attempt_number < max_retries and incident.failure_type in (
            "timeout",
            "invalid_agent_response",
            "agent_execution_failure",
            "redis_failure",
        ):
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=True,
                strategy="retry",
                reason=f"Bounded idempotent retry ({attempt_number + 1}/{max_retries}).",
            )

        if incident.agent_slug and incident.agent_slug in self._ALTERNATIVE_AGENTS:
            alt = self._ALTERNATIVE_AGENTS[incident.agent_slug]
            return RecoveryPlanDecision(
                incident_id=incident.incident_id,
                failure_type=incident.failure_type,
                safe_to_recover=True,
                strategy="alternative_agent",
                alternative_agent=alt,
                reason=f"Route failed '{incident.agent_slug}' step to alternative agent '{alt}'.",
            )

        return RecoveryPlanDecision(
            incident_id=incident.incident_id,
            failure_type=incident.failure_type,
            safe_to_recover=False,
            strategy="graceful_failure",
            reason="No safe automated recovery path remains.",
            escalate=True,
        )

    async def record_recovery_outcome(
        self,
        incident_id: str,
        *,
        strategy: str,
        success: bool,
        duration_ms: float = 0.0,
        details: dict[str, Any] | None = None,
        session: AsyncSession | None = None,
    ) -> None:
        inc = self._incidents.get(incident_id)
        if inc is None:
            return
        attempt_no = len(inc.attempts) + 1
        inc.attempts.append(
            {
                "attempt_number": attempt_no,
                "strategy": strategy,
                "success": success,
                "duration_ms": round(duration_ms, 2),
                "details": details or {},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        inc.status = "recovered" if success else "failed"
        await self._persist_attempt(
            inc=inc,
            attempt_no=attempt_no,
            strategy=strategy,
            success=success,
            duration_ms=duration_ms,
            details=details or {},
            session=session,
        )

    def list_incidents(self, *, task_id: str | None = None, limit: int = 50) -> list[IncidentRecord]:
        items = list(self._incidents.values())
        if task_id is not None:
            items = [i for i in items if i.task_id == task_id]
        items.sort(key=lambda i: i.created_at, reverse=True)
        return items[:limit]

    def get_statistics(self) -> dict[str, Any]:
        incidents = list(self._incidents.values())
        total = len(incidents)
        recovered = sum(1 for i in incidents if i.status == "recovered")
        escalated = sum(1 for i in incidents if i.status == "escalated")
        by_type: dict[str, int] = {}
        for i in incidents:
            by_type[i.failure_type] = by_type.get(i.failure_type, 0) + 1
        return {
            "total_incidents": total,
            "recovered_count": recovered,
            "escalated_count": escalated,
            "recovery_rate": round(recovered / total, 3) if total > 0 else 1.0,
            "failure_patterns": by_type,
        }

    async def _persist_incident(self, inc: IncidentRecord, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        try:
            task_uuid = None
            if inc.task_id:
                try:
                    task_uuid = UUID(inc.task_id)
                except ValueError:
                    task_uuid = None
            user_uuid = None
            if inc.user_id:
                try:
                    user_uuid = UUID(str(inc.user_id))
                except ValueError:
                    user_uuid = None
            row = FailureIncident(
                incident_id=inc.incident_id,
                task_id=task_uuid,
                task_ref=inc.task_id,
                user_id=user_uuid,
                agent_slug=inc.agent_slug,
                tool_name=inc.tool_name,
                provider_slug=inc.provider_slug,
                failure_type=inc.failure_type,
                severity=inc.severity,
                recoverable=inc.recoverable,
                status=inc.status,
                error_message=inc.error_message,
                diagnostics=inc.diagnostics,
            )
            session.add(row)
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass

    async def _persist_attempt(
        self,
        *,
        inc: IncidentRecord,
        attempt_no: int,
        strategy: str,
        success: bool,
        duration_ms: float,
        details: dict[str, Any],
        session: AsyncSession | None,
    ) -> None:
        if session is None:
            return
        try:
            from sqlalchemy import select

            row = (
                await session.execute(
                    select(FailureIncident).where(FailureIncident.incident_id == inc.incident_id)
                )
            ).scalar_one_or_none()
            if row is None:
                return
            row.status = inc.status
            att = RecoveryAttempt(
                incident_id=row.id,
                task_ref=inc.task_id,
                strategy=strategy,
                attempt_number=attempt_no,
                success=success,
                duration_ms=duration_ms,
                details=details,
            )
            session.add(att)
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


recovery_engine = FailureDetectionRecoveryEngine()
