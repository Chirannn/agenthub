"""Phase 4 orchestration workflow state, checkpointing, and approval persistence.

Revision ID: 0004_phase4_orchestration_state
Revises: 0003_phase3_agent_execution
Create Date: 2026-12-07 10:40:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_phase4_orchestration_state"
down_revision: Union[str, Sequence[str], None] = "0003_phase3_agent_execution"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("current_stage", sa.String(length=64), server_default="created", nullable=False))
    op.add_column("tasks", sa.Column("correlation_id", sa.String(length=64), nullable=True))
    op.add_column("tasks", sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("tasks", sa.Column("iteration_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("tasks", sa.Column("workflow_state", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))
    op.add_column("tasks", sa.Column("checkpoint_data", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))
    op.add_column("tasks", sa.Column("approval_request", sa.JSON(), nullable=True))
    op.create_index("ix_tasks_correlation_id", "tasks", ["correlation_id"], unique=False)

    op.add_column("subtasks", sa.Column("parallel_group", sa.Integer(), server_default="1", nullable=False))


def downgrade() -> None:
    op.drop_column("subtasks", "parallel_group")

    op.drop_index("ix_tasks_correlation_id", table_name="tasks")
    op.drop_column("tasks", "approval_request")
    op.drop_column("tasks", "checkpoint_data")
    op.drop_column("tasks", "workflow_state")
    op.drop_column("tasks", "iteration_count")
    op.drop_column("tasks", "retry_count")
    op.drop_column("tasks", "correlation_id")
    op.drop_column("tasks", "current_stage")
