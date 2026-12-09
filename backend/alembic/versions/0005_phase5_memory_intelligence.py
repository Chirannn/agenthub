"""Phase 5 memory lifecycle, pgvector HNSW index, and conversation summarization columns.

Revision ID: 0005_phase5_memory_intelligence
Revises: 0004_phase4_orchestration_state
Create Date: 2026-12-07 10:50:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_phase5_memory_intelligence"
down_revision: Union[str, Sequence[str], None] = "0004_phase4_orchestration_state"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("memory_records", sa.Column("task_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("memory_records", sa.Column("project_key", sa.String(length=128), nullable=True))
    op.add_column("memory_records", sa.Column("source", sa.String(length=64), server_default="user_explicit", nullable=False))
    op.add_column("memory_records", sa.Column("summary", sa.Text(), server_default="", nullable=False))
    op.add_column("memory_records", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.add_column("memory_records", sa.Column("confidence_score", sa.Float(), server_default="0.8", nullable=False))
    op.add_column("memory_records", sa.Column("retention_policy", sa.String(length=32), server_default="standard", nullable=False))
    op.add_column("memory_records", sa.Column("retention_status", sa.String(length=32), server_default="active", nullable=False))
    op.add_column("memory_records", sa.Column("superseded_by_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("memory_records", sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("memory_records", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("memory_records", sa.Column("feedback_score", sa.Integer(), server_default="0", nullable=False))

    with op.batch_alter_table("memory_records") as batch_op:
        batch_op.create_foreign_key(op.f("fk_memory_records_task_id_tasks"), "tasks", ["task_id"], ["id"], ondelete="SET NULL")
        batch_op.create_foreign_key(op.f("fk_memory_records_superseded_by_id_memory_records"), "memory_records", ["superseded_by_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_memory_records_task_id", "memory_records", ["task_id"], unique=False)
    op.create_index("ix_memory_records_project_key", "memory_records", ["project_key"], unique=False)
    op.create_index("ix_memory_records_content_hash", "memory_records", ["content_hash"], unique=False)
    op.create_index("ix_memory_records_user_status", "memory_records", ["user_id", "retention_status"], unique=False)
    has_vector = False
    if has_vector:
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_memory_records_embedding_cosine "
            "ON memory_records USING hnsw (embedding vector_cosine_ops)"
        )

    op.add_column("conversations", sa.Column("project_key", sa.String(length=128), nullable=True))
    op.add_column("conversations", sa.Column("summary", sa.Text(), nullable=True))
    op.add_column("conversations", sa.Column("summary_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("conversations", sa.Column("last_summarized_message_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("conversations", sa.Column("decisions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))
    op.add_column("conversations", sa.Column("constraints", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))
    op.add_column("conversations", sa.Column("unresolved_questions", sa.JSON(), server_default=sa.text("'[]'"), nullable=False))
    op.create_index("ix_conversations_project_key", "conversations", ["project_key"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_conversations_project_key", table_name="conversations")
    op.drop_column("conversations", "unresolved_questions")
    op.drop_column("conversations", "constraints")
    op.drop_column("conversations", "decisions")
    op.drop_column("conversations", "last_summarized_message_id")
    op.drop_column("conversations", "summary_updated_at")
    op.drop_column("conversations", "summary")
    op.drop_column("conversations", "project_key")

    op.execute("DROP INDEX IF EXISTS ix_memory_records_embedding_cosine")
    op.drop_index("ix_memory_records_user_status", table_name="memory_records")
    op.drop_index("ix_memory_records_content_hash", table_name="memory_records")
    op.drop_index("ix_memory_records_project_key", table_name="memory_records")
    op.drop_index("ix_memory_records_task_id", table_name="memory_records")
    op.drop_constraint(op.f("fk_memory_records_superseded_by_id_memory_records"), "memory_records", type_="foreignkey")
    op.drop_constraint(op.f("fk_memory_records_task_id_tasks"), "memory_records", type_="foreignkey")
    op.drop_column("memory_records", "feedback_score")
    op.drop_column("memory_records", "expires_at")
    op.drop_column("memory_records", "last_accessed_at")
    op.drop_column("memory_records", "superseded_by_id")
    op.drop_column("memory_records", "retention_status")
    op.drop_column("memory_records", "retention_policy")
    op.drop_column("memory_records", "confidence_score")
    op.drop_column("memory_records", "content_hash")
    op.drop_column("memory_records", "summary")
    op.drop_column("memory_records", "source")
    op.drop_column("memory_records", "project_key")
    op.drop_column("memory_records", "task_id")
