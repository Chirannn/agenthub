"""Authenticated Memory Center REST API endpoints."""

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.memory.embeddings import embedding_service
from app.memory.exceptions import MemoryNotFoundError
from app.memory.ingestion import memory_ingestion_engine
from app.memory.retention import retention_manager
from app.memory.retrieval import hybrid_retrieval_engine
from app.memory.schemas import (
    MemoryCategory,
    MemoryCreateRequest,
    MemoryFeedbackRequest,
    MemoryItemSchema,
    MemoryPreferencesSchema,
    MemorySearchRequest,
    MemorySearchResponse,
    MemoryStatsResponse,
    MemoryUpdateRequest,
    RetentionStatus,
)
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/memory", tags=["Memory Center"])


@router.get("", response_model=list[MemoryItemSchema], summary="List user memories")
async def list_memories(
    memory_type: MemoryCategory | None = Query(default=None),
    project_key: str | None = Query(default=None),
    retention_status: RetentionStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[MemoryItemSchema]:
    """Retrieve the authenticated user's memories without exposing vectors."""
    items = await hybrid_retrieval_engine.list_user_memories(
        user_id=str(current_user.id),
        memory_type=memory_type,
        project_key=project_key,
        retention_status=retention_status,
        limit=limit,
        session=session,
    )
    return [MemoryItemSchema(**item) for item in items]


@router.post("", response_model=MemoryItemSchema, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreateRequest,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryItemSchema:
    """Ingest and store an approved memory record for the authenticated user."""
    user_id = str(current_user.id)
    record, deduplicated, superseded = await memory_ingestion_engine.ingest(
        payload,
        user_id=user_id,
        session=session,
    )
    await record_audit_event(
        session,
        action="memory.stored",
        resource_type="memory",
        resource_id=record["id"],
        user_id=getattr(current_user, "id", None),
        ip_address=request.client.host if request.client else None,
        details={
            "memory_type": record["memory_type"],
            "deduplicated": deduplicated,
            "superseded_count": len(superseded),
        },
    )
    return MemoryItemSchema(**memory_ingestion_engine.to_public(record))


@router.get("/stats", response_model=MemoryStatsResponse, summary="Memory statistics")
async def get_memory_stats(
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryStatsResponse:
    """Return memory counts by category and status for the authenticated user."""
    user_id = str(current_user.id)
    items = await hybrid_retrieval_engine.list_user_memories(
        user_id=user_id,
        limit=200,
        session=session,
    )
    by_category: dict[str, int] = {
        "short_term": 0,
        "long_term": 0,
        "episodic": 0,
        "semantic": 0,
        "working": 0,
    }
    by_status: dict[str, int] = {
        "active": 0,
        "outdated": 0,
        "superseded": 0,
        "expired": 0,
    }
    with_embeddings = 0
    for item in items:
        cat = item.get("memory_type", "semantic")
        by_category[cat] = by_category.get(cat, 0) + 1
        st = item.get("retention_status", "active")
        by_status[st] = by_status.get(st, 0) + 1
        if item.get("has_embedding"):
            with_embeddings += 1

    prefs = retention_manager.get_preferences(user_id)
    return MemoryStatsResponse(
        total_memories=len(items),
        by_category=by_category,
        by_status=by_status,
        with_embeddings=with_embeddings,
        embedding_provider_configured=embedding_service.is_configured,
        memory_enabled=bool(prefs["memory_enabled"]),
        default_retention_policy=prefs["default_retention_policy"],
        recent_memories=[MemoryItemSchema(**m) for m in items[:10]],
    )


@router.get("/preferences", response_model=MemoryPreferencesSchema)
async def get_memory_preferences(current_user=Depends(get_current_user)) -> MemoryPreferencesSchema:
    """Return privacy and retention preferences for the authenticated user."""
    prefs = retention_manager.get_preferences(str(current_user.id))
    return MemoryPreferencesSchema(**prefs)


@router.put("/preferences", response_model=MemoryPreferencesSchema)
async def update_memory_preferences(
    payload: MemoryPreferencesSchema,
    current_user=Depends(get_current_user),
) -> MemoryPreferencesSchema:
    """Update privacy and retention preferences for the authenticated user."""
    prefs = retention_manager.update_preferences(
        str(current_user.id),
        memory_enabled=payload.memory_enabled,
        default_retention_policy=payload.default_retention_policy,
        auto_ingest_tasks=payload.auto_ingest_tasks,
    )
    return MemoryPreferencesSchema(**prefs)


@router.post("/search", response_model=MemorySearchResponse, summary="Semantic or hybrid memory search")
async def search_memories(
    payload: MemorySearchRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MemorySearchResponse:
    """Perform user-isolated semantic, keyword, or hybrid memory search."""
    results, mode_used, embedding_ok = await hybrid_retrieval_engine.search(
        payload,
        user_id=str(current_user.id),
        session=session,
    )
    return MemorySearchResponse(
        mode_used=mode_used,
        embedding_available=embedding_ok,
        results=[MemoryItemSchema(**r) for r in results],
    )


@router.post("/feedback", response_model=MemoryItemSchema, summary="Submit memory feedback or correction")
async def submit_memory_feedback(
    payload: MemoryFeedbackRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryItemSchema:
    """Record retrieval feedback, flag outdated memories, or apply an explicit user correction."""
    updated = await memory_ingestion_engine.apply_feedback(
        memory_id=payload.memory_id,
        user_id=str(current_user.id),
        helpful=payload.helpful,
        mark_outdated=payload.mark_outdated,
        correction_content=payload.correction_content,
        session=session,
    )
    return MemoryItemSchema(**memory_ingestion_engine.to_public(updated))


@router.get("/{memory_id}", response_model=MemoryItemSchema)
async def get_memory(
    memory_id: str,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryItemSchema:
    """Retrieve a single memory record owned by the authenticated user."""
    rec = await memory_ingestion_engine.get_memory(
        memory_id,
        user_id=str(current_user.id),
        session=session,
    )
    return MemoryItemSchema(**memory_ingestion_engine.to_public(rec))


@router.patch("/{memory_id}", response_model=MemoryItemSchema)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> MemoryItemSchema:
    """Update or correct an existing user memory record."""
    rec = await memory_ingestion_engine.update_memory(
        memory_id,
        payload,
        user_id=str(current_user.id),
        session=session,
    )
    await record_audit_event(
        session,
        action="memory.updated",
        resource_type="memory",
        resource_id=memory_id,
        user_id=getattr(current_user, "id", None),
        ip_address=request.client.host if request.client else None,
    )
    return MemoryItemSchema(**memory_ingestion_engine.to_public(rec))


@router.delete("/{memory_id}", status_code=status.HTTP_200_OK)
async def delete_memory(
    memory_id: str,
    request: Request,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """Delete a memory record owned by the authenticated user."""
    deleted = await memory_ingestion_engine.delete_memory(
        memory_id,
        user_id=str(current_user.id),
        session=session,
    )
    if not deleted:
        raise MemoryNotFoundError(f"Memory '{memory_id}' not found.")
    await record_audit_event(
        session,
        action="memory.deleted",
        resource_type="memory",
        resource_id=memory_id,
        user_id=getattr(current_user, "id", None),
        ip_address=request.client.host if request.client else None,
    )
    return {"deleted": True, "memory_id": memory_id}
