"""Unified MemoryService facade delegating to Phase 5 ingestion and hybrid retrieval engines."""

from dataclasses import dataclass, asdict
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.base.agent_errors import AgentPermissionError
from app.memory.exceptions import MemoryPermissionError, MemorySecretRejectedError, MemoryValidationError
from app.memory.ingestion import memory_ingestion_engine
from app.memory.retrieval import hybrid_retrieval_engine
from app.memory.schemas import MemoryCategory, MemoryCreateRequest, MemorySearchRequest


@dataclass
class MemoryEntry:
    """Compatibility wrapper representing a stored memory record."""

    id: str
    user_id: str | None
    conversation_id: str | None
    scope: str
    memory_type: str
    content: str
    content_hash: str
    importance_score: float
    metadata: dict[str, Any]
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MemoryService:
    """Facade bridging Phase 3 MemoryAgent contracts with the Phase 5 Memory Engine."""

    def clear_memory(self) -> None:
        memory_ingestion_engine.clear()

    async def store_memory(
        self,
        *,
        content: str,
        memory_type: MemoryCategory,
        scope: str,
        importance_score: float,
        context: AgentExecutionContext,
        policy_approved: bool,
        project_key: str | None = None,
        source: str = "agent_memory",
        metadata: dict[str, Any] | None = None,
        session: AsyncSession | None = None,
    ) -> tuple[MemoryEntry, bool]:
        """Store an approved memory via MemoryIngestionEngine with strict user isolation."""
        if not policy_approved or not context.permissions.allow_memory_write:
            raise AgentPermissionError(
                "Memory storage requires explicit memory policy approval and allow_memory_write permission.",
                agent_slug="memory",
            )
        if context.user_id is None:
            raise AgentPermissionError(
                "Memory storage requires an authenticated user_id for user isolation.",
                agent_slug="memory",
            )

        try:
            req = MemoryCreateRequest(
                content=content,
                memory_type=memory_type,
                scope=scope,
                project_key=project_key,
                source=source,
                conversation_id=context.conversation_id,
                task_id=context.task_id,
                importance_score=importance_score,
                policy_approved=policy_approved,
                metadata=metadata or {},
            )
            rec, deduplicated, _ = await memory_ingestion_engine.ingest(
                req,
                user_id=str(context.user_id),
                session=session,
            )
        except MemoryPermissionError as exc:
            raise AgentPermissionError(str(exc), agent_slug="memory") from exc
        except (MemorySecretRejectedError, MemoryValidationError) as exc:
            raise AgentPermissionError(str(exc), agent_slug="memory") from exc

        entry = MemoryEntry(
            id=rec["id"],
            user_id=rec["user_id"],
            conversation_id=rec.get("conversation_id"),
            scope=rec["scope"],
            memory_type=rec["memory_type"],
            content=rec["content"],
            content_hash=rec.get("content_hash") or "",
            importance_score=rec["importance_score"],
            metadata=rec.get("metadata", {}),
            created_at=rec.get("created_at") or "",
        )
        return entry, deduplicated

    async def retrieve_memories(
        self,
        *,
        query: str,
        context: AgentExecutionContext,
        target_user_id: str | None = None,
        memory_type: MemoryCategory | None = None,
        project_key: str | None = None,
        limit: int = 10,
        session: AsyncSession | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve memories via HybridRetrievalEngine strictly isolated to the user."""
        if context.user_id is None:
            raise AgentPermissionError(
                "Memory retrieval requires an authenticated user_id.",
                agent_slug="memory",
            )
        if target_user_id is not None:
            context.assert_user_access(target_user_id, agent_slug="memory")

        req = MemorySearchRequest(
            query=query,
            mode="hybrid",
            memory_types=[memory_type] if memory_type else None,
            project_key=project_key,
            limit=limit,
        )
        results, _, _ = await hybrid_retrieval_engine.search(
            req,
            user_id=str(context.user_id),
            session=session,
        )
        return results

    async def delete_memory(
        self,
        *,
        memory_id: str,
        context: AgentExecutionContext,
        session: AsyncSession | None = None,
    ) -> bool:
        """Delete a memory record only if owned by the requesting user."""
        if context.user_id is None:
            raise AgentPermissionError("Authentication required to delete memory.", agent_slug="memory")
        try:
            return await memory_ingestion_engine.delete_memory(
                memory_id,
                user_id=str(context.user_id),
                session=session,
            )
        except MemoryPermissionError as exc:
            raise AgentPermissionError(str(exc), agent_slug="memory") from exc


memory_service = MemoryService()
