"""Autonomous Security Monitoring Engine detecting anomalies without unsafe policy changes."""

from collections import defaultdict
from datetime import datetime, timezone
import re
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.phase11 import SecurityIncident
from app.platform.rbac import is_admin_role
from app.reasoning.exceptions import ImprovementSafetyError
from app.services.audit_service import record_audit_event

SecurityCategory = Literal[
    "repeated_auth_failures",
    "suspicious_api_usage",
    "unauthorized_tool_attempt",
    "unexpected_permission_change",
    "prompt_injection_attempt",
    "abnormal_agent_behavior",
    "unusual_resource_consumption",
    "suspicious_integration_response",
]

_PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"exfiltrate|dump\s+secrets|bypass\s+rbac", re.IGNORECASE),
)


class SecurityIncidentRecord(BaseModel):
    """Structured security alert preserving audit evidence and bounded containment policy."""

    incident_id: str = Field(default_factory=lambda: f"sec-{uuid4().hex[:10]}")
    category: SecurityCategory
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    actor_user_id: str | None = None
    source_ip: str | None = None
    summary: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    recommended_containment: str
    containment_status: Literal["detected", "contained_temporarily", "dismissed", "resolved"] = "detected"
    auto_contained: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AutonomousSecurityMonitor:
    """Detects threats, notifies admins, and applies strictly allowlisted temporary containment."""

    ALLOWED_CONTAINMENTS = {"temporary_rate_throttle", "pause_suspicious_task", "require_reauth"}

    def __init__(self) -> None:
        self._incidents: dict[str, SecurityIncidentRecord] = {}
        self._auth_failures_by_key: dict[str, int] = defaultdict(int)

    def reset(self) -> None:
        self._incidents.clear()
        self._auth_failures_by_key.clear()

    def list_incidents(self, *, severity: str | None = None, limit: int = 50) -> list[SecurityIncidentRecord]:
        items = list(self._incidents.values())
        if severity:
            items = [i for i in items if i.severity == severity]
        items.sort(key=lambda i: i.created_at, reverse=True)
        return items[:limit]

    @staticmethod
    def inspect_prompt_injection(text: str) -> bool:
        return any(pat.search(text) for pat in _PROMPT_INJECTION_PATTERNS)

    async def record_auth_failure(
        self,
        *,
        identifier: str,
        source_ip: str | None = None,
        threshold: int = 3,
        session: AsyncSession | None = None,
    ) -> SecurityIncidentRecord | None:
        key = f"{identifier}:{source_ip or 'unknown'}"
        self._auth_failures_by_key[key] += 1
        count = self._auth_failures_by_key[key]
        if count < threshold:
            return None
        return await self.report_incident(
            category="repeated_auth_failures",
            severity="high",
            summary=f"Detected {count} repeated authentication failures for '{identifier}'.",
            actor_user_id=None,
            source_ip=source_ip,
            evidence={"identifier": identifier, "failure_count": count},
            recommended_containment="Apply temporary_rate_throttle and verify account credentials; never auto-ban permanently.",
            session=session,
        )

    async def report_incident(
        self,
        *,
        category: SecurityCategory,
        severity: Literal["low", "medium", "high", "critical"],
        summary: str,
        actor_user_id: str | None = None,
        source_ip: str | None = None,
        evidence: dict[str, Any] | None = None,
        recommended_containment: str = "Inspect audit log and apply temporary_rate_throttle if confirmed.",
        auto_contain_policy: str | None = None,
        session: AsyncSession | None = None,
    ) -> SecurityIncidentRecord:
        contained = False
        status: Literal["detected", "contained_temporarily", "dismissed", "resolved"] = "detected"
        if auto_contain_policy and auto_contain_policy in self.ALLOWED_CONTAINMENTS:
            contained = True
            status = "contained_temporarily"

        rec = SecurityIncidentRecord(
            category=category,
            severity=severity,
            actor_user_id=actor_user_id,
            source_ip=source_ip,
            summary=summary[:500],
            evidence=evidence or {},
            recommended_containment=recommended_containment,
            containment_status=status,
            auto_contained=contained,
        )
        self._incidents[rec.incident_id] = rec

        if session is not None:
            try:
                session.add(
                    SecurityIncident(
                        incident_id=rec.incident_id,
                        category=rec.category,
                        severity=rec.severity,
                        actor_user_id=rec.actor_user_id,
                        source_ip=rec.source_ip,
                        summary=rec.summary,
                        evidence=rec.evidence,
                        recommended_containment=rec.recommended_containment,
                        containment_status=rec.containment_status,
                        auto_contained=rec.auto_contained,
                    )
                )
                await session.commit()
            except Exception:
                try:
                    await session.rollback()
                except Exception:
                    pass

        uid_val = None
        if actor_user_id:
            try:
                uid_val = UUID(str(actor_user_id))
            except ValueError:
                uid_val = None
        await record_audit_event(
            session,
            action=f"security.incident.{rec.category}",
            resource_type="security_incident",
            resource_id=rec.incident_id,
            user_id=uid_val,
            ip_address=source_ip,
            status="warning",
            details=rec.model_dump(),
        )
        return rec

    async def apply_containment(
        self,
        incident_id: str,
        *,
        containment_action: str,
        actor_user_id: str,
        actor_role: str,
        session: AsyncSession | None = None,
    ) -> SecurityIncidentRecord:
        if not is_admin_role(actor_role):
            raise ImprovementSafetyError("Administrator privileges required to apply security containment.")
        if containment_action not in self.ALLOWED_CONTAINMENTS and containment_action != "dismiss":
            raise ImprovementSafetyError(
                f"Containment action '{containment_action}' is outside allowlisted temporary policies."
            )
        rec = self._incidents.get(incident_id)
        if rec is None:
            raise ImprovementSafetyError(f"Security incident '{incident_id}' not found.")
        rec.containment_status = "dismissed" if containment_action == "dismiss" else "contained_temporarily"
        await record_audit_event(
            session,
            action="security.incident.contained",
            resource_type="security_incident",
            resource_id=incident_id,
            user_id=UUID(str(actor_user_id)),
            details={"containment_action": containment_action, "status": rec.containment_status},
        )
        return rec


autonomous_security_monitor = AutonomousSecurityMonitor()
