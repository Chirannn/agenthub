"""Memory Ingestion Engine: classification, relevance filtering, deduplication, conflicts, and storage."""

from datetime import datetime, timezone
import re
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.memory.deduplication import (
    compute_content_hash,
    detect_conflicting_memory_ids,
    is_near_duplicate,
)
from app.memory.embeddings import EmbeddingService, embedding_service
from app.memory.exceptions import MemoryNotFoundError, MemoryPermissionError, MemoryValidationError
from app.memory.privacy import assert_user_ownership, enforce_no_secrets, sanitize_untrusted_text
from app.memory.retention import RetentionManager, retention_manager
from app.memory.schemas import MemoryCategory, MemoryCreateRequest, MemoryUpdateRequest
from app.core.local_runtime import local_cache
from app.models.memory import MemoryRecord

logger = get_logger("agenthub.memory.ingestion")

_LOW_VALUE_FILLER = {
    "ok",
    "okay",
    "thanks",
    "thank you",
    "hello",
    "hi",
    "bye",
    "yes",
    "no",
    "cool",
    "got it",
}


class MemoryIngestionEngine:
    """Filters, classifies, embeds, deduplicates, and stores user-isolated memories."""

    def __init__(
        self,
        *,
        embeddings: EmbeddingService | None = None,
        retention: RetentionManager | None = None,
        max_entries_per_user: int = 500,
    ) -> None:
        self._records: list[dict[str, Any]] = []
        self._embeddings = embeddings or embedding_service
        self._retention = retention or retention_manager
        self._max_entries_per_user = max_entries_per_user

    def clear(self) -> None:
        self._records.clear()

    def get_user_records(self, user_id: str) -> list[dict[str, Any]]:
        """Return raw runtime records owned by user_id (auto-marking expired items)."""
        now = datetime.now(timezone.utc)
        out: list[dict[str, Any]] = []
        for rec in self._records:
            if rec.get("user_id") != user_id:
                continue
            if rec.get("retention_status") == "active" and self._retention.is_expired(rec.get("expires_at"), now=now):
                rec["retention_status"] = "expired"
            out.append(dict(rec))
        return out

    def export_user_records(self, user_id: str) -> list[dict[str, Any]]:
        """Return sanitized (non-embedding) memory records owned by user_id."""
        return [self.to_public(r) for r in self.get_user_records(user_id)]

    def delete_user_records(self, user_id: str) -> int:
        """Remove all runtime memory records owned by user_id."""
        before = len(self._records)
        self._records = [r for r in self._records if r.get("user_id") != user_id]
        return before - len(self._records)

    @staticmethod
    def is_relevant_for_ingestion(content: str) -> bool:
        """Filter out empty messages or trivial conversational filler."""
        cleaned = re.sub(r"[^a-z0-9\s]", "", content.lower()).strip()
        if len(cleaned) < 8:
            return False
        if cleaned in _LOW_VALUE_FILLER:
            return False
        return True

    @staticmethod
    def classify_memory(content: str, *, source: str = "user_explicit") -> MemoryCategory:
        """Classify content into short_term, long_term, episodic, semantic, or working."""
        lower = content.lower()
        if source in ("workflow_working", "subtask_intermediate"):
            return "working"
        if any(cue in lower for cue in ("prefer ", "preference", "always use", "my favorite", "coding style", "tone", "convention")):
            return "long_term"
        if any(cue in lower for cue in ("completed task", "resolved ", "decided ", "incident", "bug fix", "lesson learned", "yesterday", "previous task")):
            return "episodic"
        if any(cue in lower for cue in ("current request", "right now", "this session", "temporarily")):
            return "short_term"
        return "semantic"

    @staticmethod
    def score_importance(content: str, memory_type: MemoryCategory) -> float:
        """Estimate importance conservatively based on category and durability cues."""
        base = {
            "short_term": 0.35,
            "working": 0.4,
            "episodic": 0.65,
            "semantic": 0.7,
            "long_term": 0.8,
        }.get(memory_type, 0.5)
        lower = content.lower()
        if any(k in lower for k in ("architecture", "decision", "constraint", "must ", "never ", "prefer ")):
            base += 0.12
        return round(min(1.0, max(0.1, base)), 2)

    @staticmethod
    def summarize_concisely(content: str, max_chars: int = 240) -> str:
        """Produce a clean single-paragraph summary without inventing facts."""
        collapsed = " ".join(content.strip().split())
        if len(collapsed) <= max_chars:
            return collapsed
        return collapsed[: max_chars - 3].rstrip() + "..."

    async def ingest(
        self,
        request: MemoryCreateRequest,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> tuple[dict[str, Any], bool, list[str]]:
        """Validate, classify, deduplicate, resolve conflicts, embed, and persist a memory."""
        if not user_id:
            raise MemoryPermissionError("Authentication is required to store memories.")
        if not request.policy_approved:
            raise MemoryPermissionError("Memory storage requires policy/user consent approval.")

        prefs = self._retention.get_preferences(user_id)
        if not prefs.get("memory_enabled", True):
            raise MemoryPermissionError("Memory storage is disabled in user privacy preferences.")

        sanitized = sanitize_untrusted_text(request.content)
        enforce_no_secrets(sanitized)

        if not self.is_relevant_for_ingestion(sanitized):
            raise MemoryValidationError("Content was filtered as trivial or insufficient for memory retention.")

        category: MemoryCategory = request.memory_type or self.classify_memory(sanitized, source=request.source)
        policy = self._retention.resolve_policy(category, request.retention_policy)
        importance = (
            request.importance_score
            if request.importance_score is not None
            else self.score_importance(sanitized, category)
        )
        summary = self.summarize_concisely(sanitized)
        content_hash = compute_content_hash(sanitized)
        embedding = await self._embeddings.generate_embedding(sanitized)

        existing_user_records = self.get_user_records(user_id)

        # Duplicate check
        for existing in existing_user_records:
            if existing.get("retention_status") == "active" and is_near_duplicate(sanitized, embedding, existing):
                return existing, True, []

        # Conflict detection -> supersede older conflicting active memories
        superseded_ids = detect_conflicting_memory_ids(
            sanitized,
            memory_type=category,
            project_key=request.project_key,
            existing_records=existing_user_records,
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        mem_id = str(uuid4())
        expires_at = self._retention.compute_expires_at(policy)

        record: dict[str, Any] = {
            "id": mem_id,
            "user_id": user_id,
            "conversation_id": request.conversation_id,
            "task_id": request.task_id,
            "memory_type": category,
            "scope": request.scope,
            "project_key": request.project_key,
            "source": request.source,
            "content": sanitized,
            "summary": summary,
            "content_hash": content_hash,
            "embedding": embedding,
            "has_embedding": embedding is not None,
            "importance_score": importance,
            "confidence_score": request.confidence_score,
            "retention_policy": policy,
            "retention_status": "active",
            "superseded_by_id": None,
            "feedback_score": 0,
            "last_accessed_at": None,
            "expires_at": expires_at,
            "created_at": now_iso,
            "updated_at": now_iso,
            "metadata": dict(request.metadata),
        }

        if superseded_ids:
            sup_set = set(superseded_ids)
            for item in self._records:
                if item["id"] in sup_set and item["user_id"] == user_id:
                    item["retention_status"] = "superseded"
                    item["superseded_by_id"] = mem_id
                    item["updated_at"] = now_iso

        self._records.insert(0, record)

        # Enforce retention cap per user
        user_only = [r for r in self._records if r["user_id"] == user_id]
        if len(user_only) > self._max_entries_per_user:
            drop_ids = {r["id"] for r in user_only[self._max_entries_per_user :]}
            self._records = [r for r in self._records if r["id"] not in drop_ids]

        if category in ("short_term", "working"):
            await local_cache.set_json(f"memory:{user_id}:{mem_id}", self.to_public(record), ttl_seconds=14400)

        if session is not None and category in ("long_term", "episodic", "semantic"):
            try:
                user_uuid = UUID(user_id)
                conv_uuid = UUID(request.conversation_id) if request.conversation_id else None
                task_uuid = UUID(request.task_id) if request.task_id else None
                db_row = MemoryRecord(
                    id=UUID(mem_id),
                    user_id=user_uuid,
                    conversation_id=conv_uuid,
                    task_id=task_uuid,
                    scope=request.scope,
                    memory_type=category,
                    project_key=request.project_key,
                    source=request.source,
                    content=sanitized,
                    summary=summary,
                    content_hash=content_hash,
                    embedding=embedding,
                    importance_score=importance,
                    confidence_score=request.confidence_score,
                    retention_policy=policy,
                    retention_status="active",
                    metadata_json={**request.metadata, "content_hash": content_hash},
                )
                session.add(db_row)
                if superseded_ids:
                    for sid in superseded_ids:
                        res = await session.execute(
                            select(MemoryRecord).where(MemoryRecord.id == UUID(sid), MemoryRecord.user_id == user_uuid)
                        )
                        old_row = res.scalar_one_or_none()
                        if old_row is not None:
                            old_row.retention_status = "superseded"
                            old_row.superseded_by_id = UUID(mem_id)
                await session.commit()
            except Exception as exc:
                logger.debug("Skipping DB MemoryRecord insert (runtime store active): %s", exc)
                await session.rollback()

        return dict(record), False, superseded_ids

    async def get_memory(
        self,
        memory_id: str,
        *,
        user_id: str,
        session: AsyncSession | None = None,
    ) -> dict[str, Any]:
        for rec in self._records:
            if rec["id"] == memory_id:
                assert_user_ownership(rec.get("user_id"), user_id)
                return dict(rec)

        if session is not None:
            try:
                res = await session.execute(select(MemoryRecord).where(MemoryRecord.id == UUID(memory_id)))
                row = res.scalar_one_or_none()
                if row is not None:
                    assert_user_ownership(str(row.user_id) if row.user_id else None, user_id)
                    return self.db_row_to_dict(row)
            except MemoryPermissionError:
                raise
            except Exception as exc:
                logger.debug("DB get_memory skipped: %s", exc)

        raise MemoryNotFoundError(f"Memory '{memory_id}' not found.")

    async def update_memory(
        self,
        memory_id: str,
        patch: MemoryUpdateRequest,
        *,
        user_id: str,
        session: AsyncSession | None = None,
    ) -> dict[str, Any]:
        rec = await self.get_memory(memory_id, user_id=user_id, session=session)
        now_iso = datetime.now(timezone.utc).isoformat()

        if patch.content is not None:
            cleaned = sanitize_untrusted_text(patch.content)
            enforce_no_secrets(cleaned)
            rec["content"] = cleaned
            rec["summary"] = patch.summary or self.summarize_concisely(cleaned)
            rec["content_hash"] = compute_content_hash(cleaned)
            vec = await self._embeddings.generate_embedding(cleaned)
            rec["embedding"] = vec
            rec["has_embedding"] = vec is not None
        elif patch.summary is not None:
            rec["summary"] = sanitize_untrusted_text(patch.summary)

        if patch.memory_type is not None:
            rec["memory_type"] = patch.memory_type
        if patch.project_key is not None:
            rec["project_key"] = patch.project_key
        if patch.importance_score is not None:
            rec["importance_score"] = patch.importance_score
        if patch.retention_policy is not None:
            rec["retention_policy"] = patch.retention_policy
            rec["expires_at"] = self._retention.compute_expires_at(patch.retention_policy)
        if patch.retention_status is not None:
            rec["retention_status"] = patch.retention_status
        rec["updated_at"] = now_iso

        # Update runtime store
        replaced = False
        for idx, item in enumerate(self._records):
            if item["id"] == memory_id and item["user_id"] == user_id:
                self._records[idx] = rec
                replaced = True
                break
        if not replaced:
            self._records.insert(0, rec)

        if session is not None:
            try:
                res = await session.execute(
                    select(MemoryRecord).where(MemoryRecord.id == UUID(memory_id), MemoryRecord.user_id == UUID(user_id))
                )
                row = res.scalar_one_or_none()
                if row is not None:
                    row.content = rec["content"]
                    row.summary = rec["summary"]
                    row.content_hash = rec["content_hash"]
                    row.embedding = rec.get("embedding")
                    row.memory_type = rec["memory_type"]
                    row.project_key = rec.get("project_key")
                    row.importance_score = rec["importance_score"]
                    row.retention_policy = rec["retention_policy"]
                    row.retention_status = rec["retention_status"]
                    await session.commit()
            except Exception as exc:
                logger.debug("DB update_memory skipped: %s", exc)
                await session.rollback()

        return rec

    async def apply_feedback(
        self,
        *,
        memory_id: str,
        user_id: str,
        helpful: bool,
        mark_outdated: bool,
        correction_content: str | None = None,
        session: AsyncSession | None = None,
    ) -> dict[str, Any]:
        rec = await self.get_memory(memory_id, user_id=user_id, session=session)
        delta = 1 if helpful else -1
        rec["feedback_score"] = int(rec.get("feedback_score", 0)) + delta
        if mark_outdated:
            rec["retention_status"] = "outdated"
        rec["updated_at"] = datetime.now(timezone.utc).isoformat()

        for idx, item in enumerate(self._records):
            if item["id"] == memory_id:
                self._records[idx] = rec
                break

        if correction_content:
            new_rec, _, _ = await self.ingest(
                MemoryCreateRequest(
                    content=correction_content,
                    memory_type=rec["memory_type"],
                    scope=rec["scope"],
                    project_key=rec.get("project_key"),
                    source="user_correction",
                    importance_score=max(0.75, float(rec["importance_score"])),
                    confidence_score=1.0,
                    policy_approved=True,
                ),
                user_id=user_id,
                session=session,
            )
            rec["retention_status"] = "superseded"
            rec["superseded_by_id"] = new_rec["id"]
            return new_rec

        return rec

    async def delete_memory(
        self,
        memory_id: str,
        *,
        user_id: str,
        session: AsyncSession | None = None,
    ) -> bool:
        deleted_in_runtime = False
        for idx, item in enumerate(self._records):
            if item["id"] == memory_id:
                assert_user_ownership(item.get("user_id"), user_id)
                del self._records[idx]
                deleted_in_runtime = True
                break

        if session is not None:
            try:
                res = await session.execute(select(MemoryRecord).where(MemoryRecord.id == UUID(memory_id)))
                row = res.scalar_one_or_none()
                if row is not None:
                    assert_user_ownership(str(row.user_id) if row.user_id else None, user_id)
                    await session.execute(delete(MemoryRecord).where(MemoryRecord.id == UUID(memory_id)))
                    await session.commit()
                    return True
            except MemoryPermissionError:
                raise
            except Exception as exc:
                logger.debug("DB delete_memory skipped: %s", exc)
                await session.rollback()

        return deleted_in_runtime

    @staticmethod
    def db_row_to_dict(row: MemoryRecord) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "user_id": str(row.user_id) if row.user_id else None,
            "conversation_id": str(row.conversation_id) if row.conversation_id else None,
            "task_id": str(row.task_id) if row.task_id else None,
            "memory_type": row.memory_type,
            "scope": row.scope,
            "project_key": row.project_key,
            "source": row.source,
            "content": row.content,
            "summary": row.summary or row.content[:240],
            "content_hash": row.content_hash,
            "embedding": list(row.embedding) if row.embedding is not None else None,
            "has_embedding": row.embedding is not None,
            "importance_score": row.importance_score,
            "confidence_score": row.confidence_score,
            "retention_policy": row.retention_policy,
            "retention_status": row.retention_status,
            "superseded_by_id": str(row.superseded_by_id) if row.superseded_by_id else None,
            "feedback_score": row.feedback_score,
            "last_accessed_at": row.last_accessed_at.isoformat() if row.last_accessed_at else None,
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "metadata": row.metadata_json or {},
        }

    @staticmethod
    def to_public(record: dict[str, Any]) -> dict[str, Any]:
        """Return sanitized representation without exposing raw 1536-dim embedding floats."""
        return {k: v for k, v in record.items() if k != "embedding"}


memory_ingestion_engine = MemoryIngestionEngine()
