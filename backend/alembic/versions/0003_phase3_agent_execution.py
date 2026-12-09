"""Phase 3 agent execution, capability, result, and communication schema updates.

Revision ID: 0003_phase3_agent_execution
Revises: 0002_phase2_ai_management
Create Date: 2026-12-07 10:30:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_phase3_agent_execution"
down_revision: Union[str, Sequence[str], None] = "0002_phase2_ai_management"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("permission_scope", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))
    op.add_column("agents", sa.Column("default_provider", sa.String(length=64), nullable=True))
    op.add_column("agents", sa.Column("default_model", sa.String(length=128), nullable=True))
    op.add_column("agents", sa.Column("last_executed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agents", sa.Column("last_error", sa.Text(), nullable=True))

    op.add_column("execution_records", sa.Column("execution_id", sa.String(length=64), nullable=True))
    op.add_column("execution_records", sa.Column("agent_slug", sa.String(length=64), nullable=True))
    op.add_column("execution_records", sa.Column("provider_slug", sa.String(length=64), nullable=True))
    op.add_column("execution_records", sa.Column("model_identifier", sa.String(length=128), nullable=True))
    op.add_column("execution_records", sa.Column("result_payload", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))
    with op.batch_alter_table("execution_records") as batch_op:
        batch_op.alter_column("task_id", existing_type=sa.Uuid(), nullable=True)
    op.create_index("ix_execution_records_execution_id", "execution_records", ["execution_id"], unique=False)
    op.create_index("ix_execution_records_agent_slug", "execution_records", ["agent_slug"], unique=False)

    op.add_column("agent_communication_logs", sa.Column("message_id", sa.String(length=64), nullable=True))
    op.add_column("agent_communication_logs", sa.Column("sender_slug", sa.String(length=64), nullable=True))
    op.add_column("agent_communication_logs", sa.Column("receiver_slug", sa.String(length=64), nullable=True))
    with op.batch_alter_table("agent_communication_logs") as batch_op:
        batch_op.alter_column("task_id", existing_type=sa.Uuid(), nullable=True)
    op.create_index("ix_agent_communication_logs_message_id", "agent_communication_logs", ["message_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_agent_communication_logs_message_id", table_name="agent_communication_logs")
    op.alter_column("agent_communication_logs", "task_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("agent_communication_logs", "receiver_slug")
    op.drop_column("agent_communication_logs", "sender_slug")
    op.drop_column("agent_communication_logs", "message_id")

    op.drop_index("ix_execution_records_agent_slug", table_name="execution_records")
    op.drop_index("ix_execution_records_execution_id", table_name="execution_records")
    op.alter_column("execution_records", "task_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("execution_records", "result_payload")
    op.drop_column("execution_records", "model_identifier")
    op.drop_column("execution_records", "provider_slug")
    op.drop_column("execution_records", "agent_slug")
    op.drop_column("execution_records", "execution_id")

    op.drop_column("agents", "last_error")
    op.drop_column("agents", "last_executed_at")
    op.drop_column("agents", "default_model")
    op.drop_column("agents", "default_provider")
    op.drop_column("agents", "permission_scope")
