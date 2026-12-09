"""Project Workspace & Collaboration Service enforcing strict ownership and isolation."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AgentHubError, AuthorizationError, ConflictError
from app.models.phase8 import Project, ProjectComment, ProjectMember
from app.platform.organizations import organization_service
from app.platform.rbac import is_super_admin_role
from app.services.audit_service import record_audit_event


class ProjectMemberItem(BaseModel):
    member_id: str = Field(default_factory=lambda: str(uuid4()))
    project_id: str
    user_id: str
    role: Literal["owner", "editor", "viewer"] = "viewer"
    invited_by_user_id: str | None = None
    joined_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ProjectCommentItem(BaseModel):
    comment_id: str = Field(default_factory=lambda: str(uuid4()))
    project_id: str
    task_ref: str | None = None
    user_id: str
    author_name: str
    content: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ProjectSchema(BaseModel):
    project_id: str = Field(default_factory=lambda: str(uuid4()))
    owner_id: str
    organization_id: str | None = None
    name: str
    description: str = ""
    status: Literal["active", "archived"] = "active"
    summary: str = ""
    files: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=4000)
    organization_id: str | None = None


class ProjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    status: Literal["active", "archived"] | None = None
    summary: str | None = Field(default=None, max_length=8000)


class ProjectInviteRequest(BaseModel):
    user_id: str
    role: Literal["editor", "viewer"] = "viewer"


class ProjectCommentRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    task_ref: str | None = None


class ProjectService:
    """Manages project workspaces, memberships, comments, and strict isolation."""

    def __init__(self) -> None:
        self._projects: dict[str, ProjectSchema] = {}
        self._members: dict[str, list[ProjectMemberItem]] = {}
        self._comments: dict[str, list[ProjectCommentItem]] = {}

    def reset(self) -> None:
        self._projects.clear()
        self._members.clear()
        self._comments.clear()

    def _has_access(
        self,
        project: ProjectSchema,
        *,
        user_id: str,
        user_role: str = "standard_user",
        require_write: bool = False,
    ) -> bool:
        if is_super_admin_role(user_role):
            return True
        if str(project.owner_id) == str(user_id):
            return True
        members = self._members.get(project.project_id, [])
        for m in members:
            if m.user_id == str(user_id):
                if require_write:
                    return m.role in ("owner", "editor")
                return True
        return False

    def assert_access(
        self,
        project_id: str,
        *,
        user_id: str,
        user_role: str = "standard_user",
        require_write: bool = False,
        require_owner: bool = False,
    ) -> ProjectSchema:
        proj = self._projects.get(project_id)
        if proj is None:
            raise AgentHubError(f"Project '{project_id}' not found.", code="PROJECT_NOT_FOUND", status_code=404)
        if require_owner and str(proj.owner_id) != str(user_id) and not is_super_admin_role(user_role):
            raise AuthorizationError("Only the project owner can perform this action.")
        if not self._has_access(proj, user_id=user_id, user_role=user_role, require_write=require_write):
            raise AuthorizationError("You do not have access to this project.")
        return proj

    def list_projects(
        self,
        *,
        user_id: str,
        user_role: str = "standard_user",
        organization_id: str | None = None,
        include_archived: bool = False,
    ) -> list[ProjectSchema]:
        results: list[ProjectSchema] = []
        for proj in self._projects.values():
            if not include_archived and proj.status == "archived":
                continue
            if organization_id and proj.organization_id != organization_id:
                continue
            if self._has_access(proj, user_id=user_id, user_role=user_role):
                results.append(proj)
        results.sort(key=lambda p: p.updated_at, reverse=True)
        return results

    async def create_project(
        self,
        payload: ProjectCreateRequest,
        *,
        user_id: str,
        user_role: str = "standard_user",
        session: AsyncSession | None = None,
    ) -> ProjectSchema:
        if payload.organization_id:
            organization_service.assert_org_access(
                payload.organization_id, user_id=user_id, user_role=user_role
            )
        proj = ProjectSchema(
            owner_id=str(user_id),
            organization_id=payload.organization_id,
            name=payload.name,
            description=payload.description,
        )
        self._projects[proj.project_id] = proj
        self._members[proj.project_id] = [
            ProjectMemberItem(
                project_id=proj.project_id,
                user_id=str(user_id),
                role="owner",
                invited_by_user_id=str(user_id),
            )
        ]
        await self._persist_project(proj, session=session)
        await record_audit_event(
            session,
            action="project.created",
            resource_type="project",
            resource_id=proj.project_id,
            user_id=self._to_uuid(user_id),
            details={"name": proj.name, "organization_id": proj.organization_id},
        )
        return proj

    async def update_project(
        self,
        project_id: str,
        payload: ProjectUpdateRequest,
        *,
        user_id: str,
        user_role: str = "standard_user",
        session: AsyncSession | None = None,
    ) -> ProjectSchema:
        proj = self.assert_access(
            project_id, user_id=user_id, user_role=user_role, require_write=True
        )
        if payload.name is not None:
            proj.name = payload.name
        if payload.description is not None:
            proj.description = payload.description
        if payload.status is not None:
            proj.status = payload.status
        if payload.summary is not None:
            proj.summary = payload.summary
        proj.updated_at = datetime.now(timezone.utc).isoformat()
        await record_audit_event(
            session,
            action="project.updated",
            resource_type="project",
            resource_id=project_id,
            user_id=self._to_uuid(user_id),
            details={"status": proj.status, "name": proj.name},
        )
        return proj

    async def delete_project(
        self,
        project_id: str,
        *,
        user_id: str,
        user_role: str = "standard_user",
        session: AsyncSession | None = None,
    ) -> None:
        self.assert_access(
            project_id, user_id=user_id, user_role=user_role, require_owner=True
        )
        self._projects.pop(project_id, None)
        self._members.pop(project_id, None)
        self._comments.pop(project_id, None)
        await record_audit_event(
            session,
            action="project.deleted",
            resource_type="project",
            resource_id=project_id,
            user_id=self._to_uuid(user_id),
        )

    async def invite_member(
        self,
        project_id: str,
        payload: ProjectInviteRequest,
        *,
        actor_user_id: str,
        actor_role: str = "standard_user",
        session: AsyncSession | None = None,
    ) -> ProjectMemberItem:
        proj = self.assert_access(
            project_id, user_id=actor_user_id, user_role=actor_role, require_owner=True
        )
        if proj.organization_id and not organization_service.is_member(proj.organization_id, payload.user_id):
            raise AuthorizationError("Cannot invite external user outside the project's organization.")
        members = self._members.setdefault(project_id, [])
        if any(m.user_id == str(payload.user_id) for m in members):
            raise ConflictError("User is already a collaborator on this project.")
        item = ProjectMemberItem(
            project_id=project_id,
            user_id=str(payload.user_id),
            role=payload.role,
            invited_by_user_id=str(actor_user_id),
        )
        members.append(item)
        await record_audit_event(
            session,
            action="project.member.invited",
            resource_type="project_member",
            resource_id=item.member_id,
            user_id=self._to_uuid(actor_user_id),
            details={"project_id": project_id, "target_user_id": payload.user_id, "role": payload.role},
        )
        return item

    def list_members(
        self,
        project_id: str,
        *,
        user_id: str,
        user_role: str = "standard_user",
    ) -> list[ProjectMemberItem]:
        self.assert_access(project_id, user_id=user_id, user_role=user_role)
        return list(self._members.get(project_id, []))

    async def add_comment(
        self,
        project_id: str,
        payload: ProjectCommentRequest,
        *,
        user_id: str,
        author_name: str,
        user_role: str = "standard_user",
        session: AsyncSession | None = None,
    ) -> ProjectCommentItem:
        self.assert_access(project_id, user_id=user_id, user_role=user_role)
        item = ProjectCommentItem(
            project_id=project_id,
            task_ref=payload.task_ref,
            user_id=str(user_id),
            author_name=author_name,
            content=payload.content,
        )
        self._comments.setdefault(project_id, []).append(item)
        if session is not None:
            try:
                session.add(
                    ProjectComment(
                        project_id=UUID(project_id),
                        task_ref=payload.task_ref,
                        user_id=UUID(str(user_id)),
                        author_name=author_name,
                        content=payload.content,
                    )
                )
                await session.commit()
            except Exception:
                try:
                    await session.rollback()
                except Exception:
                    pass
        return item

    def list_comments(
        self,
        project_id: str,
        *,
        user_id: str,
        user_role: str = "standard_user",
    ) -> list[ProjectCommentItem]:
        self.assert_access(project_id, user_id=user_id, user_role=user_role)
        return list(self._comments.get(project_id, []))

    @staticmethod
    def _to_uuid(val: str | None) -> UUID | None:
        if not val:
            return None
        try:
            return UUID(str(val))
        except ValueError:
            return None

    async def _persist_project(self, proj: ProjectSchema, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        try:
            row = Project(
                id=UUID(proj.project_id),
                owner_id=UUID(proj.owner_id),
                organization_id=self._to_uuid(proj.organization_id),
                name=proj.name,
                description=proj.description,
                status=proj.status,
                summary=proj.summary,
            )
            session.add(row)
            await session.flush()
            session.add(
                ProjectMember(
                    project_id=row.id,
                    user_id=row.owner_id,
                    role="owner",
                    invited_by_user_id=row.owner_id,
                )
            )
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


project_service = ProjectService()
