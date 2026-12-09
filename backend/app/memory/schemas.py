"""Pydantic v2 schemas for Memory categories, search, summaries, feedback, and context."""

from typing import Any, Literal

from pydantic import BaseModel, Field

MemoryCategory = Literal["short_term", "long_term", "episodic", "semantic", "working"]
RetentionPolicy = Literal["ephemeral", "standard", "long_lived", "pinned"]
RetentionStatus = Literal["active", "outdated", "superseded", "expired"]


class MemoryItemSchema(BaseModel):
    """Public memory representation (excludes raw 1536-dim vectors)."""

    id: str
    user_id: str | None = None
    conversation_id: str | None = None
    task_id: str | None = None
    memory_type: MemoryCategory
    scope: str
    project_key: str | None = None
    source: str
    content: str
    summary: str
    importance_score: float
    confidence_score: float
    retention_policy: RetentionPolicy
    retention_status: RetentionStatus
    superseded_by_id: str | None = None
    feedback_score: int = 0
    has_embedding: bool = False
    relevance_score: float | None = None
    last_accessed_at: str | None = None
    expires_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryCreateRequest(BaseModel):
    """Request to ingest or store an approved memory."""

    content: str = Field(min_length=3, max_length=20000)
    memory_type: MemoryCategory | None = None
    scope: str = Field(default="workspace", max_length=32)
    project_key: str | None = Field(default=None, max_length=128)
    source: str = Field(default="user_explicit", max_length=64)
    conversation_id: str | None = None
    task_id: str | None = None
    importance_score: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_score: float = Field(default=0.85, ge=0.0, le=1.0)
    retention_policy: RetentionPolicy | None = None
    policy_approved: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryUpdateRequest(BaseModel):
    """User correction or lifecycle update for an existing memory."""

    content: str | None = Field(default=None, min_length=3, max_length=20000)
    summary: str | None = Field(default=None, max_length=2000)
    memory_type: MemoryCategory | None = None
    project_key: str | None = Field(default=None, max_length=128)
    importance_score: float | None = Field(default=None, ge=0.0, le=1.0)
    retention_policy: RetentionPolicy | None = None
    retention_status: RetentionStatus | None = None


class MemorySearchRequest(BaseModel):
    """Semantic, keyword, or hybrid memory search query."""

    query: str = Field(min_length=1, max_length=4000)
    mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"
    memory_types: list[MemoryCategory] | None = None
    project_key: str | None = None
    include_outdated: bool = False
    min_relevance: float = Field(default=0.0, ge=0.0, le=1.0)
    limit: int = Field(default=10, ge=1, le=50)


class MemorySearchResponse(BaseModel):
    """Search output indicating retrieval mode and whether keyword fallback occurred."""

    mode_used: str
    embedding_available: bool
    results: list[MemoryItemSchema]


class MemoryFeedbackRequest(BaseModel):
    """Retrieval feedback or explicit user correction against a memory."""

    memory_id: str
    helpful: bool = True
    mark_outdated: bool = False
    correction_content: str | None = Field(default=None, min_length=3, max_length=20000)
    comment: str | None = Field(default=None, max_length=1000)


class MemoryStatsResponse(BaseModel):
    """Aggregated memory counts and embedding availability for the authenticated user."""

    total_memories: int
    by_category: dict[str, int]
    by_status: dict[str, int]
    with_embeddings: int
    embedding_provider_configured: bool
    memory_enabled: bool
    default_retention_policy: RetentionPolicy
    recent_memories: list[MemoryItemSchema]


class MemoryPreferencesSchema(BaseModel):
    """Per-user privacy and retention preferences."""

    memory_enabled: bool = True
    default_retention_policy: RetentionPolicy = "standard"
    auto_ingest_tasks: bool = True


class ConversationCreateRequest(BaseModel):
    """Create a conversation session with optional initial messages."""

    title: str = Field(min_length=1, max_length=255)
    project_key: str | None = Field(default=None, max_length=128)
    messages: list[dict[str, str]] = Field(default_factory=list)


class ConversationMessageAppendRequest(BaseModel):
    """Append a message to an existing conversation."""

    role: Literal["user", "assistant", "system"] = "user"
    content: str = Field(min_length=1, max_length=50000)


class ConversationSummaryResponse(BaseModel):
    """Incremental conversation summary preserving decisions, constraints, and questions."""

    conversation_id: str
    title: str
    project_key: str | None = None
    summary: str
    decisions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    message_count: int = 0
    summarized_message_count: int = 0
    summary_updated_at: str | None = None


class ContextPackageSchema(BaseModel):
    """Token-budgeted, sanitized context bundle injected into authorized agents."""

    agent_slug: str
    project_key: str | None = None
    token_budget: int
    estimated_tokens: int
    retrieval_mode: str
    memories: list[MemoryItemSchema] = Field(default_factory=list)
    conversation_summary: str | None = None
    formatted_context: str = ""
