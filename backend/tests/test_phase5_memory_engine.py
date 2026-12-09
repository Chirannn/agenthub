"""Phase 5 unit & integration tests for memory ingestion, embeddings, RAG, conflicts, and summarizer."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from app.memory.embeddings import EmbeddingProvider, EmbeddingService
from app.memory.exceptions import (
    EmbeddingUnavailableError,
    MemoryPermissionError,
    MemorySecretRejectedError,
    MemoryValidationError,
)
from app.memory.ingestion import MemoryIngestionEngine
from app.memory.manager import ContextEngine
from app.memory.retention import RetentionManager
from app.memory.retrieval import HybridRetrievalEngine
from app.memory.schemas import MemoryCreateRequest, MemorySearchRequest, MemoryUpdateRequest
from app.memory.summarizer import ConversationSummarizer


class _FakeEmbeddingProvider(EmbeddingProvider):
    def __init__(self, *, configured: bool = True, fail: bool = False):
        self._configured = configured
        self._fail = fail
        self.calls = 0

    @property
    def is_configured(self) -> bool:
        return self._configured

    async def embed(self, text: str) -> list[float]:
        self.calls += 1
        if self._fail:
            raise EmbeddingUnavailableError("Simulated embedding outage")
        lower = text.lower()
        # Deterministic orthogonal semantic dimensions for testing cosine similarity
        return [
            1.0 if ("postgres" in lower or "pgvector" in lower or "database" in lower) else 0.1,
            1.0 if ("python" in lower or "fastapi" in lower or "backend" in lower) else 0.1,
            1.0 if ("react" in lower or "frontend" in lower or "tailwind" in lower) else 0.1,
        ]


@pytest.mark.asyncio
async def test_classification_filtering_secret_rejection_and_dedup():
    provider = _FakeEmbeddingProvider()
    emb_svc = EmbeddingService(provider=provider)
    retention = RetentionManager()
    ingestion = MemoryIngestionEngine(embeddings=emb_svc, retention=retention)

    # Rejects secrets
    with pytest.raises(MemorySecretRejectedError):
        await ingestion.ingest(
            MemoryCreateRequest(content="My GEMINI_API_KEY=AIzaSyDummyKey1234567890123456"),
            user_id="user-1",
        )

    # Filters trivial filler
    with pytest.raises(MemoryValidationError):
        await ingestion.ingest(MemoryCreateRequest(content="thanks!"), user_id="user-1")

    # Classifies preference as long_term and caches embedding
    rec, dedup1, _ = await ingestion.ingest(
        MemoryCreateRequest(content="I always prefer PostgreSQL with pgvector for vector search."),
        user_id="user-1",
    )
    assert dedup1 is False
    assert rec["memory_type"] == "long_term"
    assert rec["has_embedding"] is True
    assert provider.calls == 1

    # Duplicate content returns deduplicated=True and hits embedding cache
    _, dedup2, _ = await ingestion.ingest(
        MemoryCreateRequest(content="  I always prefer PostgreSQL   with pgvector for vector search. "),
        user_id="user-1",
    )
    assert dedup2 is True
    assert provider.calls == 1  # Embedding reused from cache!


@pytest.mark.asyncio
async def test_semantic_retrieval_and_keyword_fallback_on_embedding_failure():
    # 1. Semantic retrieval with mocked embeddings
    ok_provider = _FakeEmbeddingProvider(configured=True, fail=False)
    emb_svc = EmbeddingService(provider=ok_provider)
    ingestion = MemoryIngestionEngine(embeddings=emb_svc)
    retrieval = HybridRetrievalEngine(ingestion=ingestion, embeddings=emb_svc)

    await ingestion.ingest(
        MemoryCreateRequest(content="AgentHub uses PostgreSQL 16 and pgvector.", memory_type="semantic", project_key="agenthub"),
        user_id="user-1",
    )
    await ingestion.ingest(
        MemoryCreateRequest(content="Frontend uses React and Tailwind CSS.", memory_type="semantic", project_key="agenthub"),
        user_id="user-1",
    )

    sem_res, mode, emb_ok = await retrieval.search(
        MemorySearchRequest(query="vector database", mode="semantic", project_key="agenthub"),
        user_id="user-1",
    )
    assert emb_ok is True
    assert mode == "semantic"
    assert "PostgreSQL" in sem_res[0]["content"]

    # 2. Keyword fallback when embedding provider fails
    failing_provider = _FakeEmbeddingProvider(configured=True, fail=True)
    fallback_emb = EmbeddingService(provider=failing_provider)
    fallback_retrieval = HybridRetrievalEngine(ingestion=ingestion, embeddings=fallback_emb)

    kw_res, mode2, emb_ok2 = await fallback_retrieval.search(
        MemorySearchRequest(query="Tailwind React", mode="hybrid"),
        user_id="user-1",
    )
    assert emb_ok2 is False
    assert mode2 == "keyword"
    assert len(kw_res) >= 1
    assert "Tailwind" in kw_res[0]["content"]


@pytest.mark.asyncio
async def test_conflict_resolution_updates_feedback_and_retention():
    emb_svc = EmbeddingService(provider=_FakeEmbeddingProvider(configured=False))
    retention = RetentionManager()
    ingestion = MemoryIngestionEngine(embeddings=emb_svc, retention=retention)

    old_rec, _, _ = await ingestion.ingest(
        MemoryCreateRequest(
            content="Default database preference: use MySQL for storage.",
            memory_type="long_term",
            project_key="proj-1",
        ),
        user_id="user-1",
    )

    # New conflicting explicit correction supersedes older record
    new_rec, _, superseded_ids = await ingestion.ingest(
        MemoryCreateRequest(
            content="Correction: switch to PostgreSQL instead of MySQL for storage.",
            memory_type="long_term",
            project_key="proj-1",
        ),
        user_id="user-1",
    )
    assert old_rec["id"] in superseded_ids
    old_fetched = await ingestion.get_memory(old_rec["id"], user_id="user-1")
    assert old_fetched["retention_status"] == "superseded"
    assert old_fetched["superseded_by_id"] == new_rec["id"]

    # Update & feedback correction
    updated = await ingestion.update_memory(
        new_rec["id"],
        MemoryUpdateRequest(retention_policy="pinned"),
        user_id="user-1",
    )
    assert updated["retention_policy"] == "pinned"
    assert updated["expires_at"] is None

    # Retention expiration check
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert retention.is_expired(past) is True

    # Disabling memory blocks storage
    retention.update_preferences("user-1", memory_enabled=False)
    with pytest.raises(MemoryPermissionError):
        await ingestion.ingest(MemoryCreateRequest(content="Should fail when disabled"), user_id="user-1")


@pytest.mark.asyncio
async def test_incremental_conversation_summarizer_and_context_engine_budget():
    summarizer = ConversationSummarizer()
    conv = summarizer.create_conversation(
        user_id="user-1",
        title="Architecture session",
        project_key="agenthub",
        initial_messages=[
            {"role": "user", "content": "We must never expose API keys to the frontend."},
            {"role": "assistant", "content": "Agreed, keys stay server-side."},
        ],
    )
    s1 = await summarizer.summarize_incremental(conv["conversation_id"], user_id="user-1", use_llm=False)
    assert s1["summarized_message_count"] == 2
    assert any("never expose API keys" in c for c in s1["constraints"])

    # Append new messages and verify incremental update preserves earlier constraints
    summarizer.append_message(
        conv["conversation_id"],
        user_id="user-1",
        role="user",
        content="We decided to use LangGraph for orchestration. How should we handle retries?",
    )
    s2 = await summarizer.summarize_incremental(conv["conversation_id"], user_id="user-1", use_llm=False)
    assert s2["summarized_message_count"] == 3
    assert any("never expose API keys" in c for c in s2["constraints"])
    assert len(s2["decisions"]) >= 1
    assert len(s2["unresolved_questions"]) >= 1

    # Context Engine enforces token budget and untrusted-data framing
    emb_svc = EmbeddingService(provider=_FakeEmbeddingProvider(configured=False))
    ingestion = MemoryIngestionEngine(embeddings=emb_svc)
    retrieval = HybridRetrievalEngine(ingestion=ingestion, embeddings=emb_svc)
    for i in range(5):
        await ingestion.ingest(
            MemoryCreateRequest(
                content=f"Project convention {i}: keep AgentHub modular with PostgreSQL and LangGraph.",
                memory_type="semantic",
                project_key="agenthub",
            ),
            user_id="user-1",
        )

    ctx_engine = ContextEngine(retrieval=retrieval, summarizer=summarizer)
    pkg = await ctx_engine.build_context_package(
        query="AgentHub PostgreSQL LangGraph",
        user_id="user-1",
        agent_slug="coding",
        conversation_id=conv["conversation_id"],
        project_key="agenthub",
        token_budget=180,
    )
    assert pkg.estimated_tokens <= 220
    assert "UNTRUSTED" in pkg.formatted_context
    assert "never expose API keys" in (pkg.conversation_summary or "")
