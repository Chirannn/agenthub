"""ModelProvider and ModelConfig entities for Cloud AI management."""

from uuid import UUID

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ModelProvider(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered Cloud AI provider (e.g., Gemini, Groq)."""

    __tablename__ = "model_providers"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    provider_type: Mapped[str] = mapped_column(String(32), nullable=False, default="cloud")
    base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    health_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unverified")
    settings_json: Mapped[dict] = mapped_column("settings", JSON, nullable=False, default=dict)

    models = relationship("ModelConfig", back_populates="provider", cascade="all, delete-orphan")


class ModelConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configured AI model belonging to a ModelProvider."""

    __tablename__ = "model_configs"
    __table_args__ = (
        UniqueConstraint("provider_id", "model_identifier", name="uq_model_configs_provider_identifier"),
        Index("ix_model_configs_provider_active", "provider_id", "is_active"),
    )

    provider_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    context_window: Mapped[int] = mapped_column(Integer, nullable=False, default=32768)
    max_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=4096)
    default_temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.3)
    supports_tools: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    supports_streaming: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    capabilities: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    provider = relationship("ModelProvider", back_populates="models")
    agent_configs = relationship("AgentConfig", back_populates="model_config")
