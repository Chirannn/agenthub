"""Project Workspace & Collaboration REST API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.memory.ingestion import memory_ingestion_engine
from app.memory.summarizer import conversation_summarizer
from app.orchestration.engine import get_orchestration_engine
from app.platform.projects import (
    ProjectCommentItem,
    ProjectCommentRequest,
    ProjectCreateRequest,
    ProjectInviteRequest,
    ProjectMemberItem,
    ProjectSchema,
    ProjectUpdateRequest,
    project_service,
)

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get("", response_model=list[ProjectSchema], summary="List accessible projects")
async def list_projects(
    organization_id: str | None = Query(default=None),
    include_archived: bool = Query(default=False),
    current_user=Depends(get_current_user),
) -> list[ProjectSchema]:
    """Return projects owned by or shared with the current user."""
    return project_service.list_projects(
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        organization_id=organization_id,
        include_archived=include_archived,
    )


@router.post("", response_model=ProjectSchema, status_code=status.HTTP_201_CREATED, summary="Create project")
async def create_project(
    payload: ProjectCreateRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectSchema:
    """Create a new isolated project workspace."""
    return await project_service.create_project(
        payload,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )


@router.get("/{project_id}", response_model=ProjectSchema, summary="Get project details")
async def get_project(
    project_id: str,
    current_user=Depends(get_current_user),
) -> ProjectSchema:
    """Return a single project if the user has access."""
    return project_service.assert_access(
        project_id,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
    )


@router.patch("/{project_id}", response_model=ProjectSchema, summary="Update or archive project")
async def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectSchema:
    """Rename, update summary, or archive a project."""
    return await project_service.update_project(
        project_id,
        payload,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete project")
async def delete_project(
    project_id: str,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a project (owner or super admin only)."""
    await project_service.delete_project(
        project_id,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )


@router.get("/{project_id}/workspace", summary="Get project-scoped tasks, conversations, memories, and files")
async def get_project_workspace_bundle(
    project_id: str,
    current_user=Depends(get_current_user),
) -> dict[str, Any]:
    """Return isolated project workspace data without mixing other projects or private chats."""
    uid = str(current_user.id)
    role = getattr(current_user, "role", "standard_user")
    proj = project_service.assert_access(project_id, user_id=uid, user_role=role)

    all_tasks = await get_orchestration_engine().list_tasks(user_id=None if str(proj.owner_id) != uid else uid)
    project_tasks = [
        {
            "task_id": str(t["task_id"]),
            "title": str(t.get("task_objective") or t.get("original_user_request", ""))[:160],
            "execution_status": t.get("execution_status"),
            "final_response": t.get("final_response", ""),
            "timestamps": t.get("timestamps", {}),
        }
        for t in all_tasks
        if str((t.get("permissions") or {}).get("project_key") or (t.get("permissions") or {}).get("project_id") or "")
        == project_id
    ]
    # Never expose private conversations of other users
    user_convs = [
        c
        for c in conversation_summarizer.list_conversations(user_id=uid)
        if c.get("project_key") == project_id
    ]
    user_memories = [
        m
        for m in memory_ingestion_engine.get_user_records(uid)
        if m.get("project_key") == project_id
    ]
    return {
        "project": proj.model_dump(),
        "tasks": project_tasks,
        "conversations": user_convs,
        "memories": user_memories,
        "files": proj.files,
        "members": [m.model_dump() for m in project_service.list_members(project_id, user_id=uid, user_role=role)],
        "comments": [c.model_dump() for c in project_service.list_comments(project_id, user_id=uid, user_role=role)],
    }


@router.post("/{project_id}/members", response_model=ProjectMemberItem, status_code=status.HTTP_201_CREATED)
async def invite_project_member(
    project_id: str,
    payload: ProjectInviteRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectMemberItem:
    """Invite a collaborator to a project (owner only)."""
    return await project_service.invite_member(
        project_id,
        payload,
        actor_user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )


@router.get("/{project_id}/comments", response_model=list[ProjectCommentItem])
async def list_project_comments(
    project_id: str,
    current_user=Depends(get_current_user),
) -> list[ProjectCommentItem]:
    return project_service.list_comments(
        project_id,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
    )


@router.post("/{project_id}/comments", response_model=ProjectCommentItem, status_code=status.HTTP_201_CREATED)
async def add_project_comment(
    project_id: str,
    payload: ProjectCommentRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProjectCommentItem:
    author = getattr(current_user, "full_name", None) or getattr(current_user, "username", "Member")
    return await project_service.add_comment(
        project_id,
        payload,
        user_id=str(current_user.id),
        author_name=author,
        user_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )
