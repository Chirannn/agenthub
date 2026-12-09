"""Phase 11 ORM entities: learning signals, optimization experiments, security incidents, and resource advice."""

from uuid import UUID

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class LearningSignal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authorized operational learning signal derived from evaluations, tools, feedback, and outcomes."""

    __tablename__ = "autonomous_learning_signals"
    __table_args__ = (
        Index("ix_learning_signals_type_component", "signal_type", "component_name"),
    )

    signal_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    signal_type: Mapped[str] = mapped_column(String(64), nullable=False)
    component_name: Mapped[str] = mapped_column(String(128), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="observed")
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)


class OptimizationExperiment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned adaptive optimization experiment with evidence, risk, approval, and rollback state."""

    __tablename__ = "agent_optimization_experiments"
    __table_args__ = (
        Index("ix_opt_experiments_target_status", "target_area", "approval_status"),
    )

    experiment_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    version_tag: Mapped[str] = mapped_column(String(48), nullable=False, default="v1")
    target_area: Mapped[str] = mapped_column(String(64), nullable=False)
    target_component: Mapped[str] = mapped_column(String(128), nullable=False)
    current_behavior: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    proposed_behavior: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    expected_benefit: Mapped[str] = mapped_column(Text, nullable=False, default="")
    supporting_evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    potential_risks: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evaluation_method: Mapped[str] = mapped_column(String(128), nullable=False, default="sandbox_benchmark")
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    actual_results: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    previous_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class SecurityIncident(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Autonomous security detection incident and bounded containment record."""

    __tablename__ = "autonomous_security_incidents"
    __table_args__ = (
        Index("ix_sec_incidents_severity_status", "severity", "containment_status"),
    )

    incident_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="medium")
    actor_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    recommended_containment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    containment_status: Mapped[str] = mapped_column(String(32), nullable=False, default="detected")
    auto_contained: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resolved_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class ResourceRecommendation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Measurable token, provider, latency, and concurrency resource optimization advice."""

    __tablename__ = "autonomous_resource_recommendations"
    __table_args__ = (
        Index("ix_res_rec_category_status", "category", "status"),
    )

    recommendation_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    target_component: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    estimated_token_savings: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_savings_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False, default="")
