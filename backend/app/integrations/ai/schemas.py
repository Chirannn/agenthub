"""Standardized dataclasses and schemas for the Cloud AI integration layer."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ProviderHealthState(str, Enum):
    """Granular health and configuration state for a Cloud AI provider."""

    CONNECTED = "connected"
    CONFIGURED = "configured"
    UNCONFIGURED = "unconfigured"
    UNAVAILABLE = "unavailable"
    AUTH_FAILED = "authentication_failed"
    RATE_LIMITED = "rate_limited"
    ERROR = "error"


@dataclass(slots=True)
class TokenUsage:
    """Normalized token accounting metadata across AI providers."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(slots=True)
class AIContentPart:
    """Single multimodal content part inside an AIMessage."""

    type: str  # "text" | "image_base64" | "image_url"
    text: str | None = None
    mime_type: str | None = None
    data_base64: str | None = None
    url: str | None = None
    detail: str | None = None


@dataclass(slots=True)
class AIMessage:
    """Normalized chat/completion message supporting text and multimodal parts."""

    role: str
    content: str
    parts: list[AIContentPart] = field(default_factory=list)

    @property
    def has_images(self) -> bool:
        """True if this message carries any image parts."""
        return any(p.type in ("image_base64", "image_url") for p in self.parts)


@dataclass(slots=True)
class AIRequest:
    """Provider-agnostic AI generation request."""

    messages: list[AIMessage]
    model: str | None = None
    provider: str | None = None
    system_instruction: str | None = None
    temperature: float = 0.3
    max_tokens: int = 2048
    agent_slug: str | None = None
    allow_fallback: bool = True
    has_side_effects: bool = False
    required_capabilities: list[str] = field(default_factory=list)
    task_category: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def has_images(self) -> bool:
        """True if any message in this request contains image parts."""
        return any(msg.has_images for msg in self.messages)


@dataclass(slots=True)
class AIResponse:
    """Provider-agnostic AI generation response with telemetry and fallback info."""

    provider: str
    model: str
    content: str
    usage: TokenUsage
    latency_ms: float
    fallback_used: bool = False
    original_provider: str | None = None
    fallback_reason: str | None = None
    estimated_cost_usd: float | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AIStreamEvent:
    """Normalized streaming event emitted during SSE or WebSocket generation."""

    event: str  # status | fallback | delta | usage | done | error
    provider: str
    model: str
    delta: str = ""
    content: str = ""
    usage: TokenUsage | None = None
    latency_ms: float | None = None
    fallback_used: bool = False
    original_provider: str | None = None
    fallback_reason: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProviderModelInfo:
    """Metadata describing a model offered by a Cloud AI provider."""

    id: str
    display_name: str
    provider: str
    version: str | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    supports_streaming: bool = True
    input_modalities: list[str] = field(default_factory=lambda: ["text"])
    output_modalities: list[str] = field(default_factory=lambda: ["text"])
    supports_text: bool = True
    supports_vision: bool = False
    supports_ocr: bool = False
    supports_image_generation: bool = False
    supports_audio: bool = False
    supports_video: bool = False
    supports_tool_calling: bool = False
    supports_structured_output: bool = False
    categories: list[str] = field(default_factory=lambda: ["text"])
    available: bool = True
    deprecated: bool = False
    source: str = "provider_api"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ProviderStatus:
    """Sanitized provider configuration and connectivity report (never includes keys)."""

    slug: str
    name: str
    configured: bool
    model_configured: bool
    active_model: str | None
    health: ProviderHealthState
    detail: str
    latency_ms: float | None = None
    last_success_at: str | None = None
    checked_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
