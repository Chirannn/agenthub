"""Task, Subtask, ExecutionRecord, and AgentCommunicationLog entities."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Task(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Top-level orchestrated user or system task."""

    __tablename__ = "tasks"
    __table_args__ = (
        Index("ix_tasks_user_status", "user_id", "status"),
        Index("ix_tasks_status_priority", "status", "priority"),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    current_stage: Mapped[str] = mapped_column(String(64), nullable=False, default="created")
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    iteration_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    input_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    workflow_state: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    checkpoint_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    approval_request: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="tasks")
    conversation = relationship("Conversation", back_populates="tasks")
    subtasks = relationship("Subtask", back_populates="task", cascade="all, delete-orphan")
    execution_records = relationship("ExecutionRecord", back_populates="task", cascade="all, delete-orphan")
    communication_logs = relationship("AgentCommunicationLog", back_populates="task", cascade="all, delete-orphan")


class Subtask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Decomposed unit of work assigned to a specialized agent."""

    __tablename__ = "subtasks"
    __table_args__ = (
        Index("ix_subtasks_task_order", "task_id", "step_order"),
        Index("ix_subtasks_status", "status"),
    )

    task_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    step_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    parallel_group: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    depends_on: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    result_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    task = relationship("Task", back_populates="subtasks")
    agent = relationship("Agent", back_populates="assigned_subtasks")
    execution_records = relationship("ExecutionRecord", back_populates="subtask")


class ExecutionRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Execution telemetry and result record for an agent invocation."""

    __tablename__ = "execution_records"
    __table_args__ = (
        Index("ix_execution_records_task_status", "task_id", "status"),
    )

    execution_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    task_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    subtask_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("subtasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    agent_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    agent_slug: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    model_config_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_configs.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_identifier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result_payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    trace_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    task = relationship("Task", back_populates="execution_records")
    subtask = relationship("Subtask", back_populates="execution_records")
    agent = relationship("Agent", back_populates="execution_records")
    tool_executions = relationship("ToolExecutionRecord", back_populates="execution_record")


class AgentCommunicationLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Inter-agent message trace within an orchestrated task or standalone execution."""

    __tablename__ = "agent_communication_logs"
    __table_args__ = (
        Index("ix_agent_comm_logs_task_created", "task_id", "created_at"),
    )

    message_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    task_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    sender_agent_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    recipient_agent_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    sender_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    receiver_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message_type: Mapped[str] = mapped_column(String(48), nullable=False, default="handoff")
    summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    task = relationship("Task", back_populates="communication_logs")
