"""Agent and AgentConfig entities."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Agent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered specialized agent definition."""

    __tablename__ = "agents"
    __table_args__ = (
        Index("ix_agents_role_status", "role", "status"),
    )

    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="IDLE")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    capabilities: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    permission_scope: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    default_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    default_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    configs = relationship("AgentConfig", back_populates="agent", cascade="all, delete-orphan")
    messages = relationship("Message", back_populates="agent")
    assigned_subtasks = relationship("Subtask", back_populates="agent")
    execution_records = relationship("ExecutionRecord", back_populates="agent")


class AgentConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Runtime configuration and model binding for an agent."""

    __tablename__ = "agent_configs"
    __table_args__ = (
        Index("ix_agent_configs_agent_active", "agent_id", "is_active"),
    )

    agent_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    model_config_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_configs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.3)
    max_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=4096)
    max_iterations: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    tool_names: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    agent = relationship("Agent", back_populates="configs")
    model_config = relationship("ModelConfig", back_populates="agent_configs")
