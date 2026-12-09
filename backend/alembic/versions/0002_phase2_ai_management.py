"""Phase 2 columns for usage telemetry, fallback tracking, and dynamic routing.

Revision ID: 0002_phase2_ai_management
Revises: 0001_initial_schema
Create Date: 2026-12-07 10:15:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_phase2_ai_management"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("model_providers", sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("model_providers", sa.Column("is_fallback", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("model_configs", sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False))

    op.add_column("usage_statistics", sa.Column("duration_ms", sa.Float(), nullable=True))
    op.add_column("usage_statistics", sa.Column("success", sa.Boolean(), server_default=sa.text("true"), nullable=False))
    op.add_column("usage_statistics", sa.Column("fallback_used", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("usage_statistics", sa.Column("fallback_from_provider", sa.String(length=64), nullable=True))
    op.add_column("usage_statistics", sa.Column("error_message", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("usage_statistics", "error_message")
    op.drop_column("usage_statistics", "fallback_from_provider")
    op.drop_column("usage_statistics", "fallback_used")
    op.drop_column("usage_statistics", "success")
    op.drop_column("usage_statistics", "duration_ms")

    op.drop_column("model_configs", "is_default")
    op.drop_column("model_providers", "is_fallback")
    op.drop_column("model_providers", "is_default")
