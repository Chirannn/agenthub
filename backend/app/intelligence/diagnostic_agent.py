"""Autonomous Diagnostic Reporter distinguishing symptoms from root causes with confidence scores."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.autonomy.recovery import recovery_engine
from app.autonomy.self_diagnosis import self_diagnostic_engine


class DiagnosticIncidentReport(BaseModel):
    """Structured diagnostic report separating observed symptoms from probable root cause."""

    incident_id: str = Field(default_factory=lambda: str(uuid4()))
    affected_component: str
    detected_problem: str
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)
    symptom: str
    probable_root_cause: str
    confidence: float = Field(ge=0.0, le=1.0)
    recommended_action: str
    risk_level: Literal["low", "medium", "high", "critical"] = "medium"
    requires_human_intervention: bool = False
    recovery_status: str = "detected"
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AutonomousDiagnosticReporter:
    """Extends subsystem diagnosis & recovery incidents into root-cause diagnostic reports (no CoT)."""

    async def generate_reports(self) -> list[DiagnosticIncidentReport]:
        diag = await self_diagnostic_engine.run_diagnosis()
        reports: list[DiagnosticIncidentReport] = []

        for finding in diag.findings:
            if finding.subsystem == "database":
                root_cause = "PostgreSQL server unreachable, misconfigured credentials, or exhausted pool."
                confidence = 0.93
                human_req = True
                risk: Literal["low", "medium", "high", "critical"] = "critical"
            elif finding.subsystem == "redis":
                root_cause = "Redis daemon offline or connection timeout; local fallback active."
                confidence = 0.9
                human_req = False
                risk = "medium"
            elif finding.subsystem == "providers":
                root_cause = "Missing or invalid GEMINI_API_KEY / GROQ_API_KEY configuration."
                confidence = 0.95
                human_req = True
                risk = "medium"
            elif finding.subsystem == "tools":
                root_cause = "Upstream tool error, validation failure, or external domain block."
                confidence = 0.8
                human_req = False
                risk = "medium"
            else:
                root_cause = f"Observed operational degradation inside '{finding.subsystem}' subsystem."
                confidence = 0.78
                human_req = finding.severity in ("high", "critical")
                risk = "high" if finding.severity in ("high", "critical") else "medium"

            reports.append(
                DiagnosticIncidentReport(
                    incident_id=finding.finding_id,
                    affected_component=finding.subsystem,
                    detected_problem=finding.summary,
                    supporting_evidence=finding.evidence,
                    symptom=finding.summary,
                    probable_root_cause=root_cause,
                    confidence=confidence,
                    recommended_action=finding.recommended_action,
                    risk_level=risk,
                    requires_human_intervention=human_req,
                    recovery_status="awaiting_remediation" if human_req else "auto_recoverable",
                )
            )

        for inc in recovery_engine.list_incidents(limit=10):
            reports.append(
                DiagnosticIncidentReport(
                    incident_id=inc.incident_id,
                    affected_component=inc.agent_slug or inc.tool_name or inc.provider_slug or "orchestration",
                    detected_problem=inc.error_message,
                    supporting_evidence={
                        "failure_type": inc.failure_type,
                        "attempts": inc.attempts,
                        "external_cause": inc.external_cause,
                    },
                    symptom=f"{inc.failure_type}: {inc.error_message[:140]}",
                    probable_root_cause=(
                        "External provider/network transient error"
                        if inc.external_cause
                        else f"Internal {inc.failure_type} condition"
                    ),
                    confidence=0.85 if inc.attempts else 0.72,
                    recommended_action=(
                        "Already recovered"
                        if inc.status == "recovered"
                        else "Inspect incident diagnostics and escalate or approve retry."
                    ),
                    risk_level="high" if inc.status == "escalated" else "medium",
                    requires_human_intervention=inc.status in ("escalated", "failed") or not inc.recoverable,
                    recovery_status=inc.status,
                )
            )
        return reports


diagnostic_reporter = AutonomousDiagnosticReporter()
