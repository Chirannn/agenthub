"""Phase 6 tool registry metadata, execution audit fields, and approval tracking columns.

Revision ID: 0006_phase6_tools_and_integrations
Revises: 0005_phase5_memory_intelligence
Create Date: 2026-12-07 11:06:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_phase6_tools_and_integrations"
down_revision: Union[str, Sequence[str], None] = "0005_phase5_memory_intelligence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tool_registry", sa.Column("output_schema", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))
    op.add_column("tool_registry", sa.Column("required_permissions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))
    op.add_column("tool_registry", sa.Column("capabilities", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))
    op.add_column("tool_registry", sa.Column("integration_name", sa.String(length=100), nullable=True))
    op.add_column("tool_registry", sa.Column("is_external", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("tool_registry", sa.Column("health_status", sa.String(length=32), server_default="healthy", nullable=False))
    op.add_column("tool_registry", sa.Column("config_metadata", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))

    op.add_column("tool_execution_records", sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("tool_execution_records", sa.Column("task_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("tool_execution_records", sa.Column("tool_name", sa.String(length=100), server_default="", nullable=False))
    op.add_column("tool_execution_records", sa.Column("approval_status", sa.String(length=32), server_default="not_required", nullable=False))
    op.add_column("tool_execution_records", sa.Column("approved_by_user_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("tool_execution_records", sa.Column("idempotency_key", sa.String(length=128), nullable=True))
    op.add_column("tool_execution_records", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tool_execution_records", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tool_execution_records", sa.Column("metadata", sa.JSON(), server_default=sa.text("'{}'"), nullable=False))

    with op.batch_alter_table("tool_execution_records") as batch_op:
        batch_op.create_foreign_key(op.f("fk_tool_execution_records_user_id_users"), "users", ["user_id"], ["id"], ondelete="SET NULL")
        batch_op.create_foreign_key(op.f("fk_tool_execution_records_task_id_tasks"), "tasks", ["task_id"], ["id"], ondelete="SET NULL")
        batch_op.create_foreign_key(op.f("fk_tool_execution_records_approved_by_user_id_users"), "users", ["approved_by_user_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_tool_execution_records_user_id", "tool_execution_records", ["user_id"], unique=False)
    op.create_index("ix_tool_execution_records_task_id", "tool_execution_records", ["task_id"], unique=False)
    op.create_index("ix_tool_execution_records_idempotency_key", "tool_execution_records", ["idempotency_key"], unique=False)
    op.create_index("ix_tool_exec_user_tool_created", "tool_execution_records", ["user_id", "tool_name", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_tool_exec_user_tool_created", table_name="tool_execution_records")
    op.drop_index("ix_tool_execution_records_idempotency_key", table_name="tool_execution_records")
    op.drop_index("ix_tool_execution_records_task_id", table_name="tool_execution_records")
    op.drop_index("ix_tool_execution_records_user_id", table_name="tool_execution_records")
    op.drop_constraint(op.f("fk_tool_execution_records_approved_by_user_id_users"), "tool_execution_records", type_="foreignkey")
    op.drop_constraint(op.f("fk_tool_execution_records_task_id_tasks"), "tool_execution_records", type_="foreignkey")
    op.drop_constraint(op.f("fk_tool_execution_records_user_id_users"), "tool_execution_records", type_="foreignkey")

    op.drop_column("tool_execution_records", "metadata")
    op.drop_column("tool_execution_records", "completed_at")
    op.drop_column("tool_execution_records", "started_at")
    op.drop_column("tool_execution_records", "idempotency_key")
    op.drop_column("tool_execution_records", "approved_by_user_id")
    op.drop_column("tool_execution_records", "approval_status")
    op.drop_column("tool_execution_records", "tool_name")
    op.drop_column("tool_execution_records", "task_id")
    op.drop_column("tool_execution_records", "user_id")

    op.drop_column("tool_registry", "config_metadata")
    op.drop_column("tool_registry", "health_status")
    op.drop_column("tool_registry", "is_external")
    op.drop_column("tool_registry", "integration_name")
    op.drop_column("tool_registry", "capabilities")
    op.drop_column("tool_registry", "required_permissions")
    op.drop_column("tool_registry", "output_schema")
