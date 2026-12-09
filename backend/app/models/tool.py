"""ToolRegistry and ToolExecutionRecord entities."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ToolRegistry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Catalog of registered agent tools and their JSON schemas."""

    __tablename__ = "tool_registry"
    __table_args__ = (
        Index("ix_tool_registry_category_enabled", "category", "is_enabled"),
    )

    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    input_schema: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_schema: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    required_permissions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    capabilities: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    integration_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_external: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    health_status: Mapped[str] = mapped_column(String(32), nullable=False, default="healthy")
    config_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")

    executions = relationship("ToolExecutionRecord", back_populates="tool", cascade="all, delete-orphan")


class ToolExecutionRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit and telemetry log for individual tool invocations."""

    __tablename__ = "tool_execution_records"
    __table_args__ = (
        Index("ix_tool_executions_tool_status", "tool_id", "status"),
        Index("ix_tool_exec_user_tool_created", "user_id", "tool_name", "created_at"),
    )

    tool_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tool_registry.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    execution_record_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("execution_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    task_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_required")
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    arguments_json: Mapped[dict] = mapped_column("arguments", JSON, nullable=False, default=dict)
    result_json: Mapped[dict] = mapped_column("result", JSON, nullable=False, default=dict)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    tool = relationship("ToolRegistry", back_populates="executions")
    execution_record = relationship("ExecutionRecord", back_populates="tool_executions")
