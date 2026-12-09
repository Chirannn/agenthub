"""Phase 11 autonomous intelligence, learning, optimization, security, and resource tables.

Revision ID: 0009_phase11_autonomous_intelligence
Revises: 0008_phase8_platform_ux_enterprise
Create Date: 2026-12-07 22:55:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_phase11_autonomous_intelligence"
down_revision: Union[str, Sequence[str], None] = "0008_phase8_platform_ux_enterprise"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "autonomous_learning_signals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("signal_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("signal_type", sa.String(length=64), nullable=False),
        sa.Column("component_name", sa.String(length=128), nullable=False),
        sa.Column("outcome", sa.String(length=32), server_default="observed", nullable=False),
        sa.Column("score", sa.Float(), server_default="0.5", nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("metadata", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )
    op.create_index("ix_autonomous_learning_signals_signal_id", "autonomous_learning_signals", ["signal_id"], unique=True)
    op.create_index("ix_learning_signals_type_component", "autonomous_learning_signals", ["signal_type", "component_name"])

    op.create_table(
        "agent_optimization_experiments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("experiment_id", sa.String(length=64), nullable=False),
        sa.Column("version_tag", sa.String(length=48), server_default="v1", nullable=False),
        sa.Column("target_area", sa.String(length=64), nullable=False),
        sa.Column("target_component", sa.String(length=128), nullable=False),
        sa.Column("current_behavior", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("proposed_behavior", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("expected_benefit", sa.Text(), server_default="", nullable=False),
        sa.Column("supporting_evidence", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("potential_risks", sa.Text(), server_default="", nullable=False),
        sa.Column("evaluation_method", sa.String(length=128), server_default="sandbox_benchmark", nullable=False),
        sa.Column("approval_status", sa.String(length=32), server_default="pending", nullable=False),
        sa.Column("actual_results", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("previous_snapshot", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("approved_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_agent_optimization_experiments_experiment_id", "agent_optimization_experiments", ["experiment_id"], unique=True)
    op.create_index("ix_opt_experiments_target_status", "agent_optimization_experiments", ["target_area", "approval_status"])

    op.create_table(
        "autonomous_security_incidents",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("incident_id", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=24), server_default="medium", nullable=False),
        sa.Column("actor_user_id", sa.String(length=64), nullable=True),
        sa.Column("source_ip", sa.String(length=64), nullable=True),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("evidence", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("recommended_containment", sa.Text(), server_default="", nullable=False),
        sa.Column("containment_status", sa.String(length=32), server_default="detected", nullable=False),
        sa.Column("auto_contained", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("resolved_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_autonomous_security_incidents_incident_id", "autonomous_security_incidents", ["incident_id"], unique=True)
    op.create_index("ix_sec_incidents_severity_status", "autonomous_security_incidents", ["severity", "containment_status"])

    op.create_table(
        "autonomous_resource_recommendations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("recommendation_id", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("target_component", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("estimated_token_savings", sa.Integer(), server_default="0", nullable=False),
        sa.Column("estimated_cost_savings_usd", sa.Float(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="pending", nullable=False),
        sa.Column("evidence", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("recommended_action", sa.Text(), server_default="", nullable=False),
    )
    op.create_index("ix_autonomous_resource_recommendations_recommendation_id", "autonomous_resource_recommendations", ["recommendation_id"], unique=True)
    op.create_index("ix_res_rec_category_status", "autonomous_resource_recommendations", ["category", "status"])


def downgrade() -> None:
    op.drop_table("autonomous_resource_recommendations")
    op.drop_table("autonomous_security_incidents")
    op.drop_table("agent_optimization_experiments")
    op.drop_table("autonomous_learning_signals")
