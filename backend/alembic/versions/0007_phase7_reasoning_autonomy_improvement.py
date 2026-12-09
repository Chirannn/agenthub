"""Phase 7 reasoning, self-evaluation, recovery, performance, autonomy, and self-improvement tables.

Revision ID: 0007_phase7_reasoning_autonomy_improvement
Revises: 0006_phase6_tools_and_integrations
Create Date: 2026-12-07 21:35:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_phase7_reasoning_autonomy_improvement"
down_revision: Union[str, Sequence[str], None] = "0006_phase6_tools_and_integrations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reasoning_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("task_id", sa.Uuid(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task_ref", sa.String(length=64), nullable=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("organization_id", sa.String(length=64), nullable=True),
        sa.Column("objective", sa.Text(), server_default="", nullable=False),
        sa.Column("task_category", sa.String(length=64), server_default="problem_solving", nullable=False),
        sa.Column("complexity", sa.String(length=32), server_default="medium", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="analyzed", nullable=False),
        sa.Column("missing_information", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("assumptions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("decisions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("evidence_summary", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("analysis_payload", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("confidence_score", sa.Float(), server_default="0.5", nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=True),
    )
    op.create_index("ix_reasoning_sessions_task_id", "reasoning_sessions", ["task_id"], unique=False)
    op.create_index("ix_reasoning_sessions_task_ref", "reasoning_sessions", ["task_ref"], unique=False)
    op.create_index("ix_reasoning_sessions_user_status", "reasoning_sessions", ["user_id", "status"], unique=False)

    op.create_table(
        "execution_strategies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("reasoning_session_id", sa.Uuid(as_uuid=True), sa.ForeignKey("reasoning_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("strategy_name", sa.String(length=64), nullable=False),
        sa.Column("complexity_tier", sa.String(length=32), server_default="medium", nullable=False),
        sa.Column("plan_id", sa.String(length=64), nullable=True),
        sa.Column("parallelism", sa.Integer(), server_default="1", nullable=False),
        sa.Column("max_retries", sa.Integer(), server_default="2", nullable=False),
        sa.Column("max_iterations", sa.Integer(), server_default="8", nullable=False),
        sa.Column("risk_level", sa.String(length=32), server_default="low", nullable=False),
        sa.Column("rationale", sa.Text(), server_default="", nullable=False),
        sa.Column("fallback_strategy", sa.String(length=64), server_default="graceful_failure", nullable=False),
        sa.Column("metadata", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )
    op.create_index("ix_execution_strategies_session", "execution_strategies", ["reasoning_session_id"], unique=False)
    op.create_index("ix_execution_strategies_plan_id", "execution_strategies", ["plan_id"], unique=False)

    op.create_table(
        "task_evaluations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("evaluation_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("task_id", sa.Uuid(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task_ref", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("subtask_step_id", sa.String(length=64), nullable=True),
        sa.Column("evaluation_status", sa.String(length=32), server_default="PASS", nullable=False),
        sa.Column("quality_score", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("confidence_score", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("criteria_scores", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("passed_criteria", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("failed_criteria", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("missing_requirements", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("recommended_actions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("evidence_summary", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("revision_triggered", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_index("ix_task_evaluations_task_ref", "task_evaluations", ["task_ref"], unique=False)
    op.create_index("ix_task_evaluations_user_status", "task_evaluations", ["user_id", "evaluation_status"], unique=False)

    op.create_table(
        "agent_performance",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("agent_slug", sa.String(length=64), nullable=False),
        sa.Column("total_executions", sa.Integer(), server_default="0", nullable=False),
        sa.Column("success_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failure_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("external_failure_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("verification_pass_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("verification_total_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_duration_ms", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("avg_duration_ms", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("total_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("feedback_score_sum", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("feedback_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tool_dependencies", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("last_executed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_performance_slug", "agent_performance", ["agent_slug"], unique=True)

    op.create_table(
        "failure_incidents",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("incident_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("task_id", sa.Uuid(as_uuid=True), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("task_ref", sa.String(length=64), nullable=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agent_slug", sa.String(length=64), nullable=True),
        sa.Column("tool_name", sa.String(length=100), nullable=True),
        sa.Column("provider_slug", sa.String(length=64), nullable=True),
        sa.Column("failure_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), server_default="medium", nullable=False),
        sa.Column("recoverable", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="detected", nullable=False),
        sa.Column("error_message", sa.Text(), server_default="", nullable=False),
        sa.Column("diagnostics", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )
    op.create_index("ix_failure_incidents_type_status", "failure_incidents", ["failure_type", "status"], unique=False)
    op.create_index("ix_failure_incidents_task_ref", "failure_incidents", ["task_ref"], unique=False)

    op.create_table(
        "recovery_attempts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("incident_id", sa.Uuid(as_uuid=True), sa.ForeignKey("failure_incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_ref", sa.String(length=64), nullable=True),
        sa.Column("strategy", sa.String(length=64), nullable=False),
        sa.Column("attempt_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("success", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("details", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    )
    op.create_index("ix_recovery_attempts_incident", "recovery_attempts", ["incident_id"], unique=False)

    op.create_table(
        "improvement_proposals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("change_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=64), server_default="reliability", nullable=False),
        sa.Column("problem_description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("proposed_modification", sa.Text(), nullable=False),
        sa.Column("expected_benefit", sa.Text(), server_default="", nullable=False),
        sa.Column("affected_components", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("risk_level", sa.String(length=32), server_default="low", nullable=False),
        sa.Column("rollback_plan", sa.Text(), server_default="", nullable=False),
        sa.Column("test_status", sa.String(length=32), server_default="not_run", nullable=False),
        sa.Column("approval_status", sa.String(length=32), server_default="pending", nullable=False),
        sa.Column("deployment_status", sa.String(length=32), server_default="not_deployed", nullable=False),
    )
    op.create_index("ix_improvement_proposals_statuses", "improvement_proposals", ["approval_status", "deployment_status"], unique=False)

    op.create_table(
        "proposed_code_changes",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("proposal_id", sa.Uuid(as_uuid=True), sa.ForeignKey("improvement_proposals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.String(length=300), nullable=False),
        sa.Column("change_type", sa.String(length=32), server_default="patch", nullable=False),
        sa.Column("unified_diff", sa.Text(), server_default="", nullable=False),
        sa.Column("original_checksum", sa.String(length=64), nullable=True),
        sa.Column("regression_test_code", sa.Text(), server_default="", nullable=False),
    )
    op.create_index("ix_proposed_code_changes_proposal", "proposed_code_changes", ["proposal_id"], unique=False)

    op.create_table(
        "change_validations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("proposal_id", sa.Uuid(as_uuid=True), sa.ForeignKey("improvement_proposals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("passed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("stdout", sa.Text(), server_default="", nullable=False),
        sa.Column("stderr", sa.Text(), server_default="", nullable=False),
        sa.Column("tests_run", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("sandbox_isolated", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.create_index("ix_change_validations_proposal", "change_validations", ["proposal_id"], unique=False)

    op.create_table(
        "change_approvals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("proposal_id", sa.Uuid(as_uuid=True), sa.ForeignKey("improvement_proposals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("decided_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_change_approvals_proposal", "change_approvals", ["proposal_id"], unique=False)

    op.create_table(
        "autonomy_configurations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("organization_id", sa.String(length=64), nullable=True),
        sa.Column("autonomy_level", sa.Integer(), server_default="2", nullable=False),
        sa.Column("max_allowed_level", sa.Integer(), server_default="3", nullable=False),
        sa.Column("max_iterations", sa.Integer(), server_default="8", nullable=False),
        sa.Column("max_retries", sa.Integer(), server_default="2", nullable=False),
        sa.Column("execution_budget_tokens", sa.Integer(), server_default="25000", nullable=False),
        sa.Column("require_approval_for_external", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_autonomy_config_scope", "autonomy_configurations", ["user_id", "organization_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_autonomy_config_scope", table_name="autonomy_configurations")
    op.drop_table("autonomy_configurations")
    op.drop_index("ix_change_approvals_proposal", table_name="change_approvals")
    op.drop_table("change_approvals")
    op.drop_index("ix_change_validations_proposal", table_name="change_validations")
    op.drop_table("change_validations")
    op.drop_index("ix_proposed_code_changes_proposal", table_name="proposed_code_changes")
    op.drop_table("proposed_code_changes")
    op.drop_index("ix_improvement_proposals_statuses", table_name="improvement_proposals")
    op.drop_table("improvement_proposals")
    op.drop_index("ix_recovery_attempts_incident", table_name="recovery_attempts")
    op.drop_table("recovery_attempts")
    op.drop_index("ix_failure_incidents_task_ref", table_name="failure_incidents")
    op.drop_index("ix_failure_incidents_type_status", table_name="failure_incidents")
    op.drop_table("failure_incidents")
    op.drop_index("ix_agent_performance_slug", table_name="agent_performance")
    op.drop_table("agent_performance")
    op.drop_index("ix_task_evaluations_user_status", table_name="task_evaluations")
    op.drop_index("ix_task_evaluations_task_ref", table_name="task_evaluations")
    op.drop_table("task_evaluations")
    op.drop_index("ix_execution_strategies_plan_id", table_name="execution_strategies")
    op.drop_index("ix_execution_strategies_session", table_name="execution_strategies")
    op.drop_table("execution_strategies")
    op.drop_index("ix_reasoning_sessions_user_status", table_name="reasoning_sessions")
    op.drop_index("ix_reasoning_sessions_task_ref", table_name="reasoning_sessions")
    op.drop_index("ix_reasoning_sessions_task_id", table_name="reasoning_sessions")
    op.drop_table("reasoning_sessions")
