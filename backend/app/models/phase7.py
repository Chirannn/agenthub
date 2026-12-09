"""Phase 7 ORM entities: reasoning, evaluations, performance, recovery, autonomy, and self-improvement."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ReasoningSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured reasoning session capturing problem analysis, decisions, and evidence."""

    __tablename__ = "reasoning_sessions"
    __table_args__ = (
        Index("ix_reasoning_sessions_task_ref", "task_ref"),
        Index("ix_reasoning_sessions_user_status", "user_id", "status"),
    )

    task_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    task_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    organization_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="")
    task_category: Mapped[str] = mapped_column(String(64), nullable=False, default="problem_solving")
    complexity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="analyzed")
    missing_information: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    assumptions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    decisions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    evidence_summary: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    analysis_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)

    strategies = relationship(
        "ExecutionStrategy",
        back_populates="reasoning_session",
        cascade="all, delete-orphan",
    )


class ExecutionStrategy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Selected adaptive execution strategy and budget bounds for a reasoning session."""

    __tablename__ = "execution_strategies"
    __table_args__ = (
        Index("ix_execution_strategies_session", "reasoning_session_id"),
    )

    reasoning_session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reasoning_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    strategy_name: Mapped[str] = mapped_column(String(64), nullable=False)
    complexity_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    plan_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    parallelism: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    max_iterations: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="low")
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    fallback_strategy: Mapped[str] = mapped_column(String(64), nullable=False, default="graceful_failure")
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)

    reasoning_session = relationship("ReasoningSession", back_populates="strategies")


class TaskEvaluation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured self-evaluation and reflection record for tasks and subtasks."""

    __tablename__ = "task_evaluations"
    __table_args__ = (
        Index("ix_task_evaluations_task_ref", "task_ref"),
        Index("ix_task_evaluations_user_status", "user_id", "evaluation_status"),
    )

    evaluation_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    task_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    task_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    subtask_step_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evaluation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PASS")
    quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    criteria_scores: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    passed_criteria: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    failed_criteria: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    missing_requirements: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    recommended_actions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    evidence_summary: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    revision_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AgentPerformance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Aggregated historical performance metrics per specialized agent."""

    __tablename__ = "agent_performance"
    __table_args__ = (
        Index("ix_agent_performance_slug", "agent_slug", unique=True),
    )

    agent_slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    total_executions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    external_failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verification_pass_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verification_total_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    feedback_score_sum: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    feedback_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_dependencies: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    last_executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FailureIncident(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Detected failure incident across agents, tools, providers, or infrastructure."""

    __tablename__ = "failure_incidents"
    __table_args__ = (
        Index("ix_failure_incidents_type_status", "failure_type", "status"),
        Index("ix_failure_incidents_task_ref", "task_ref"),
    )

    incident_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    task_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
    )
    task_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    agent_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    provider_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    recoverable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="detected")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    diagnostics: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    recovery_attempts = relationship(
        "RecoveryAttempt",
        back_populates="incident",
        cascade="all, delete-orphan",
    )


class RecoveryAttempt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Bounded recovery attempt linked to a failure incident."""

    __tablename__ = "recovery_attempts"
    __table_args__ = (
        Index("ix_recovery_attempts_incident", "incident_id"),
    )

    incident_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("failure_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    task_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    incident = relationship("FailureIncident", back_populates="recovery_attempts")


class ImprovementProposal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Evidence-backed self-improvement proposal requiring validation and approval."""

    __tablename__ = "improvement_proposals"
    __table_args__ = (
        Index("ix_improvement_proposals_statuses", "approval_status", "deployment_status"),
    )

    change_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="reliability")
    problem_description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    proposed_modification: Mapped[str] = mapped_column(Text, nullable=False)
    expected_benefit: Mapped[str] = mapped_column(Text, nullable=False, default="")
    affected_components: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="low")
    rollback_plan: Mapped[str] = mapped_column(Text, nullable=False, default="")
    test_status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_run")
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    deployment_status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_deployed")

    code_changes = relationship(
        "ProposedCodeChange",
        back_populates="proposal",
        cascade="all, delete-orphan",
    )
    validations = relationship(
        "ChangeValidation",
        back_populates="proposal",
        cascade="all, delete-orphan",
    )
    approvals = relationship(
        "ChangeApproval",
        back_populates="proposal",
        cascade="all, delete-orphan",
    )


class ProposedCodeChange(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Proposed patch and regression test associated with an ImprovementProposal."""

    __tablename__ = "proposed_code_changes"
    __table_args__ = (
        Index("ix_proposed_code_changes_proposal", "proposal_id"),
    )

    proposal_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("improvement_proposals.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String(300), nullable=False)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False, default="patch")
    unified_diff: Mapped[str] = mapped_column(Text, nullable=False, default="")
    original_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    regression_test_code: Mapped[str] = mapped_column(Text, nullable=False, default="")

    proposal = relationship("ImprovementProposal", back_populates="code_changes")


class ChangeValidation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Sandboxed validation execution result for an ImprovementProposal."""

    __tablename__ = "change_validations"
    __table_args__ = (
        Index("ix_change_validations_proposal", "proposal_id"),
    )

    proposal_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("improvement_proposals.id", ondelete="CASCADE"),
        nullable=False,
    )
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stdout: Mapped[str] = mapped_column(Text, nullable=False, default="")
    stderr: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tests_run: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    sandbox_isolated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    proposal = relationship("ImprovementProposal", back_populates="validations")


class ChangeApproval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit administrative approval or rejection record for a proposed change."""

    __tablename__ = "change_approvals"
    __table_args__ = (
        Index("ix_change_approvals_proposal", "proposal_id"),
    )

    proposal_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("improvement_proposals.id", ondelete="CASCADE"),
        nullable=False,
    )
    decided_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    proposal = relationship("ImprovementProposal", back_populates="approvals")


class AutonomyConfiguration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted autonomy level and safety budget settings per user or organization."""

    __tablename__ = "autonomy_configurations"
    __table_args__ = (
        Index("ix_autonomy_config_scope", "user_id", "organization_id"),
    )

    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    organization_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    autonomy_level: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    max_allowed_level: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_iterations: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    execution_budget_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=25000)
    require_approval_for_external: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
