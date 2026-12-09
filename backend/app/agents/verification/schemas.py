"""Input and structured verification result schemas."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class VerificationInput(AgentInputBase):
    """Validated input payload for the Verification Agent."""

    target_output: Any = ""
    artifact_ids: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    reference_sources: list[dict[str, str]] = Field(default_factory=list)
    test_results: dict[str, Any] | None = None


class VerificationOutput(BaseModel):
    """Structured audit report produced by the Verification Agent."""

    verification_status: Literal["PASS", "PASS_WITH_WARNINGS", "FAIL", "NEEDS_REVIEW"]
    passed_checks: list[str] = Field(default_factory=list)
    failed_checks: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    correction_recommendations: list[str] = Field(default_factory=list)
    deterministic_checks: dict[str, Any] = Field(default_factory=dict)
