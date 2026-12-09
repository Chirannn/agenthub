"""Pydantic v2 schemas for Cloud AI providers, model routing, streaming, and usage."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelProviderHealthSchema(BaseModel):
    """Sanitized provider status and health telemetry (never exposes API keys)."""

    slug: str
    name: str
    configured: bool
    model_configured: bool
    active_model: str | None
    health: str
    available: bool
    detail: str
    latency_ms: float | None = None
    last_success_at: str | None = None
    checked_at: str
    auth_failures: int = 0
    rate_limit_hits: int = 0
    is_default: bool = False
    is_fallback: bool = False
    is_approved: bool = True


class AvailableModelSchema(BaseModel):
    """Metadata describing an available Cloud AI model."""

    id: str
    display_name: str
    provider: str
    version: str | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    supports_streaming: bool = True
    input_modalities: list[str] = Field(default_factory=lambda: ["text"])
    output_modalities: list[str] = Field(default_factory=lambda: ["text"])
    supports_text: bool = True
    supports_vision: bool = False
    supports_ocr: bool = False
    supports_image_generation: bool = False
    supports_audio: bool = False
    supports_video: bool = False
    supports_tool_calling: bool = False
    supports_structured_output: bool = False
    categories: list[str] = Field(default_factory=lambda: ["text"])
    available: bool = True
    deprecated: bool = False
    source: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentModelBindingSchema(BaseModel):
    """Model override assignment for a specialized AgentHub agent role."""

    provider: str = Field(min_length=2, max_length=64)
    model: str | None = Field(default=None, max_length=128)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)


class PricingRuleSchema(BaseModel):
    """Optional pricing rates (USD per 1M tokens) configured by an operator."""

    input_per_1m_usd: float = Field(ge=0.0)
    output_per_1m_usd: float = Field(ge=0.0)


class ModelRoutingConfigSchema(BaseModel):
    """Current AI routing, fallback, generation, and agent-assignment configuration."""

    default_provider: str
    default_models: dict[str, str]
    fallback_enabled: bool
    fallback_provider: str | None
    approved_providers: list[str]
    default_temperature: float
    default_max_tokens: int
    agent_assignments: dict[str, AgentModelBindingSchema] = Field(default_factory=dict)
    pricing: dict[str, PricingRuleSchema] = Field(default_factory=dict)


class UpdateModelConfigRequest(BaseModel):
    """Authorized request payload to dynamically update AI routing configuration."""

    default_provider: str | None = Field(default=None, min_length=2, max_length=64)
    default_models: dict[str, str] | None = None
    fallback_enabled: bool | None = None
    fallback_provider: str | None = Field(default=None, max_length=64)
    approved_providers: list[str] | None = None
    default_temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    default_max_tokens: int | None = Field(default=None, ge=1, le=128000)
    agent_assignments: dict[str, AgentModelBindingSchema] | None = None
    pricing: dict[str, PricingRuleSchema] | None = None


class UpdateModelConfigResponse(BaseModel):
    """Response confirming applied routing configuration and PostgreSQL persistence."""

    persisted: bool
    config: ModelRoutingConfigSchema


class ChatMessageInput(BaseModel):
    """Validated message input for Cloud AI generation/streaming."""

    role: Literal["system", "user", "assistant"] = "user"
    content: str = Field(min_length=1, max_length=100000)


class AIGenerateRequestSchema(BaseModel):
    """Request payload for unified non-streaming or streaming AI completion."""

    messages: list[ChatMessageInput] = Field(min_length=1, max_length=100)
    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=128)
    system_instruction: str | None = Field(default=None, max_length=32000)
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=1, le=32768)
    agent_slug: str | None = Field(default=None, max_length=64)
    allow_fallback: bool = True
    has_side_effects: bool = False


class TokenUsageSchema(BaseModel):
    """Token counts reported by the executing Cloud AI provider."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class AIGenerateResponseSchema(BaseModel):
    """Standardized response returned by /api/v1/models/generate."""

    provider: str
    model: str
    content: str
    usage: TokenUsageSchema
    latency_ms: float
    fallback_used: bool
    original_provider: str | None = None
    fallback_reason: str | None = None
    estimated_cost_usd: float | None = None


class UsageTotalsSchema(BaseModel):
    """Aggregated token and request totals."""

    requests: int
    successful_requests: int
    failed_requests: int
    fallback_events: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float | None = None


class UsageProviderBreakdownSchema(BaseModel):
    """Per-provider aggregated usage metrics."""

    provider: str
    requests: int
    successes: int
    failures: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class UsageRecordSchema(BaseModel):
    """Single historical AI request or fallback record."""

    id: str
    provider_slug: str
    model_identifier: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    duration_ms: float | None = None
    success: bool
    fallback_used: bool
    fallback_from_provider: str | None = None
    error_message: str | None = None
    estimated_cost_usd: float | None = None
    request_type: str
    agent_slug: str | None = None
    created_at: str | None = None


class UsageSummaryResponseSchema(BaseModel):
    """Response schema for GET /api/v1/models/usage."""

    source: str
    totals: UsageTotalsSchema
    by_provider: list[UsageProviderBreakdownSchema]
    recent_requests: list[UsageRecordSchema]
    fallback_history: list[UsageRecordSchema]
