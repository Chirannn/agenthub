"""Global Search REST API endpoint."""

from fastapi import APIRouter, Depends, Query

from app.api.v1.endpoints.auth import get_current_user
from app.platform.search import SearchResponse, global_search_service

router = APIRouter(prefix="/search", tags=["Global Search"])


@router.get("", response_model=SearchResponse, summary="Search across authorized platform resources")
async def global_search(
    q: str = Query(min_length=1, max_length=200),
    category: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1000),
    current_user=Depends(get_current_user),
) -> SearchResponse:
    """Search tasks, projects, conversations, memories, files, agents, tools, and authorized proposals."""
    return await global_search_service.search(
        query=q,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        category=category,
        limit=limit,
        offset=offset,
    )
