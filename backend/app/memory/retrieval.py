"""Local semantic (cosine similarity), keyword fallback, and hybrid memory retrieval engine."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.memory.embeddings import EmbeddingService, embedding_service
from app.memory.exceptions import MemoryPermissionError
from app.memory.ingestion import MemoryIngestionEngine, memory_ingestion_engine
from app.memory.ranking import compute_hybrid_score
from app.memory.schemas import MemorySearchRequest
from app.models.memory import MemoryRecord

logger = get_logger("agenthub.memory.retrieval")


class HybridRetrievalEngine:
    """Retrieves user-isolated memories via local cosine similarity or lexical fallback."""

    def __init__(
        self,
        *,
        ingestion: MemoryIngestionEngine | None = None,
        embeddings: EmbeddingService | None = None,
    ) -> None:
        self._ingestion = ingestion or memory_ingestion_engine
        self._embeddings = embeddings or embedding_service

    async def search(
        self,
        request: MemorySearchRequest,
        *,
        user_id: str | None,
        session: AsyncSession | None = None,
    ) -> tuple[list[dict[str, Any]], str, bool]:
        """Search user memories and return (ranked_public_records, mode_used, embedding_available)."""
        if not user_id:
            raise MemoryPermissionError("Authentication is required to search memories.")

        query_vec: list[float] | None = None
        if request.mode in ("hybrid", "semantic"):
            query_vec = await self._embeddings.generate_embedding(request.query)

        embedding_available = query_vec is not None
        effective_mode = request.mode if embedding_available else "keyword"

        candidates_by_id: dict[str, dict[str, Any]] = {}

        # 1. SQLite query when DB session is available (user-isolated + metadata-filtered)
        if session is not None:
            try:
                user_uuid = UUID(user_id)
                stmt = select(MemoryRecord).where(MemoryRecord.user_id == user_uuid)
                if not request.include_outdated:
                    stmt = stmt.where(MemoryRecord.retention_status == "active")
                if request.memory_types:
                    stmt = stmt.where(MemoryRecord.memory_type.in_(request.memory_types))
                if request.project_key:
                    stmt = stmt.where(MemoryRecord.project_key == request.project_key)

                stmt = stmt.order_by(desc(MemoryRecord.updated_at)).limit(500)

                res = await session.execute(stmt)
                for row in res.scalars().all():
                    d = self._ingestion.db_row_to_dict(row)
                    candidates_by_id[d["id"]] = d
            except Exception as exc:
                logger.debug("DB memory query skipped (using runtime memory store): %s", exc)

        # 2. Merge runtime user records (ensures working/short-term and test records are searched)
        for rec in self._ingestion.get_user_records(user_id):
            if not request.include_outdated and rec.get("retention_status") != "active":
                continue
            if request.memory_types and rec.get("memory_type") not in request.memory_types:
                continue
            if request.project_key and rec.get("project_key") != request.project_key:
                continue
            candidates_by_id.setdefault(rec["id"], rec)

        now_iso = datetime.now(timezone.utc).isoformat()
        ranked: list[dict[str, Any]] = []
        for cand in candidates_by_id.values():
            score = compute_hybrid_score(
                query=request.query,
                query_embedding=query_vec,
                candidate=cand,
                mode=effective_mode,
            )
            if score < request.min_relevance:
                continue
            if score == 0.0 and request.min_relevance == 0.0:
                # In explicit query searches, still omit completely zero-match items unless query is '*'
                if request.query.strip() != "*":
                    continue
            cand["last_accessed_at"] = now_iso
            public = self._ingestion.to_public(cand)
            public["relevance_score"] = score
            ranked.append(public)

        ranked.sort(key=lambda r: (r["relevance_score"], r["importance_score"]), reverse=True)
        return ranked[: request.limit], effective_mode, embedding_available

    async def list_user_memories(
        self,
        *,
        user_id: str,
        memory_type: str | None = None,
        project_key: str | None = None,
        retention_status: str | None = None,
        limit: int = 50,
        session: AsyncSession | None = None,
    ) -> list[dict[str, Any]]:
        """List memories belonging strictly to the authenticated user."""
        records_by_id: dict[str, dict[str, Any]] = {}

        if session is not None:
            try:
                stmt = select(MemoryRecord).where(MemoryRecord.user_id == UUID(user_id))
                if memory_type:
                    stmt = stmt.where(MemoryRecord.memory_type == memory_type)
                if project_key:
                    stmt = stmt.where(MemoryRecord.project_key == project_key)
                if retention_status:
                    stmt = stmt.where(MemoryRecord.retention_status == retention_status)
                stmt = stmt.order_by(desc(MemoryRecord.updated_at)).limit(limit)
                res = await session.execute(stmt)
                for row in res.scalars().all():
                    d = self._ingestion.db_row_to_dict(row)
                    records_by_id[d["id"]] = d
            except Exception as exc:
                logger.debug("DB list_user_memories skipped: %s", exc)

        for rec in self._ingestion.get_user_records(user_id):
            if memory_type and rec.get("memory_type") != memory_type:
                continue
            if project_key and rec.get("project_key") != project_key:
                continue
            if retention_status and rec.get("retention_status") != retention_status:
                continue
            records_by_id.setdefault(rec["id"], rec)

        items = [self._ingestion.to_public(r) for r in records_by_id.values()]
        items.sort(key=lambda x: x.get("updated_at") or x.get("created_at") or "", reverse=True)
        return items[:limit]


hybrid_retrieval_engine = HybridRetrievalEngine()
