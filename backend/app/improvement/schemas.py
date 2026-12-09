"""Pydantic v2 schemas for the Controlled Self-Improvement and Change Management system."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class ProposedPatchItem(BaseModel):
    """Proposed code diff and regression test (never auto-applied to production)."""

    file_path: str
    change_type: Literal["patch", "config_recommendation", "prompt_tuning", "regression_test"] = "patch"
    unified_diff: str = ""
    original_checksum: str | None = None
    regression_test_code: str = ""


class ValidationReport(BaseModel):
    """Result of isolated sandbox validation for a proposed change."""

    passed: bool
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    tests_run: int = 0
    duration_ms: float = 0.0
    sandbox_isolated: bool = True
    validated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ApprovalRecordItem(BaseModel):
    """Administrative approval or rejection audit record."""

    decision: Literal["approved", "rejected"]
    decided_by_user_id: str | None = None
    comment: str | None = None
    decided_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ImprovementProposalSchema(BaseModel):
    """Evidence-backed self-improvement proposal requiring validation & admin approval."""

    change_id: str = Field(default_factory=lambda: f"chg-{uuid4().hex[:10]}")
    title: str
    category: Literal[
        "agent_routing",
        "prompt_template",
        "timeout_tuning",
        "retrieval_optimization",
        "workflow_efficiency",
        "model_selection",
        "code_patch",
        "provider_reliability",
    ]
    problem_description: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    proposed_modification: str
    expected_benefit: str
    affected_components: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    rollback_plan: str
    test_status: Literal["not_run", "passed", "failed"] = "not_run"
    approval_status: Literal["pending", "approved", "rejected"] = "pending"
    deployment_status: Literal["not_deployed", "deployed", "rolled_back"] = "not_deployed"
    patches: list[ProposedPatchItem] = Field(default_factory=list)
    validation: ValidationReport | None = None
    approval: ApprovalRecordItem | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ChangeDecisionRequest(BaseModel):
    """Optional comment when approving, rejecting, deploying, or rolling back a change."""

    comment: str | None = Field(default=None, max_length=2000)


class CreateProposalRequest(BaseModel):
    """Manual/diagnostic request to generate a bounded improvement proposal."""

    title: str = Field(min_length=4, max_length=200)
    category: Literal[
        "agent_routing",
        "prompt_template",
        "timeout_tuning",
        "retrieval_optimization",
        "workflow_efficiency",
        "model_selection",
        "code_patch",
        "provider_reliability",
    ] = "code_patch"
    problem_description: str = Field(min_length=5, max_length=4000)
    evidence: dict[str, Any] = Field(default_factory=dict)
    proposed_modification: str = Field(min_length=5, max_length=4000)
    expected_benefit: str = Field(default="Improved reliability and lower failure rate", max_length=1000)
    affected_file: str | None = None
    unified_diff: str = ""
    regression_test_code: str = ""
    risk_level: Literal["low", "medium", "high"] = "low"
