"""Multi-Tenant Organization & Member Management Service with strict isolation."""

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AgentHubError, AuthorizationError, ConflictError
from app.models.phase8 import Organization, OrganizationMember
from app.platform.rbac import VALID_ROLES, is_admin_role, is_super_admin_role
from app.services.audit_service import record_audit_event


class OrganizationMemberSchema(BaseModel):
    member_id: str = Field(default_factory=lambda: str(uuid4()))
    organization_id: str
    user_id: str
    role: str = "standard_user"
    invited_by_user_id: str | None = None
    joined_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class OrganizationSchema(BaseModel):
    organization_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    slug: str
    description: str = ""
    plan_tier: str = "enterprise"
    is_active: bool = True
    settings: dict[str, Any] = Field(default_factory=dict)
    usage_limits: dict[str, Any] = Field(
        default_factory=lambda: {"monthly_token_limit": 500000, "max_projects": 50}
    )
    created_by_user_id: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class OrganizationCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str = Field(default="", max_length=2000)
    plan_tier: str = Field(default="enterprise", max_length=32)


class OrganizationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None
    settings: dict[str, Any] | None = None
    usage_limits: dict[str, Any] | None = None


class OrganizationMemberAddRequest(BaseModel):
    user_id: str
    role: str = "standard_user"


class OrganizationMemberUpdateRequest(BaseModel):
    role: str


class OrganizationService:
    """Enforces multi-tenant organization isolation and member role administration."""

    def __init__(self) -> None:
        self._orgs: dict[str, OrganizationSchema] = {}
        self._members: dict[str, list[OrganizationMemberSchema]] = {}

    def reset(self) -> None:
        self._orgs.clear()
        self._members.clear()

    def get_user_org_ids(self, user_id: str) -> set[str]:
        uid = str(user_id)
        return {
            org_id
            for org_id, members in self._members.items()
            if any(m.user_id == uid for m in members)
        }

    def is_member(self, organization_id: str, user_id: str) -> bool:
        return any(m.user_id == str(user_id) for m in self._members.get(organization_id, []))

    def get_member_role(self, organization_id: str, user_id: str) -> str | None:
        for m in self._members.get(organization_id, []):
            if m.user_id == str(user_id):
                return m.role
        return None

    def assert_org_access(
        self,
        organization_id: str,
        *,
        user_id: str,
        user_role: str = "standard_user",
        require_admin: bool = False,
    ) -> OrganizationSchema:
        org = self._orgs.get(organization_id)
        if org is None:
            raise AgentHubError(
                f"Organization '{organization_id}' not found.",
                code="ORGANIZATION_NOT_FOUND",
                status_code=404,
            )
        if is_super_admin_role(user_role):
            return org
        member_role = self.get_member_role(organization_id, user_id)
        if member_role is None:
            raise AuthorizationError("Cross-organization access denied.")
        if require_admin and member_role not in ("org_admin", "super_admin", "admin"):
            raise AuthorizationError("Organization administrator role required.")
        return org

    def list_organizations(self, *, user_id: str, user_role: str = "standard_user") -> list[OrganizationSchema]:
        if is_super_admin_role(user_role):
            return list(self._orgs.values())
        allowed = self.get_user_org_ids(user_id)
        return [org for oid, org in self._orgs.items() if oid in allowed]

    async def create_organization(
        self,
        payload: OrganizationCreateRequest,
        *,
        user_id: str,
        session: AsyncSession | None = None,
    ) -> OrganizationSchema:
        if any(o.slug == payload.slug for o in self._orgs.values()):
            raise ConflictError(f"Organization slug '{payload.slug}' already exists.")
        org = OrganizationSchema(
            name=payload.name,
            slug=payload.slug,
            description=payload.description,
            plan_tier=payload.plan_tier,
            created_by_user_id=str(user_id),
        )
        self._orgs[org.organization_id] = org
        self._members[org.organization_id] = [
            OrganizationMemberSchema(
                organization_id=org.organization_id,
                user_id=str(user_id),
                role="org_admin",
                invited_by_user_id=str(user_id),
            )
        ]
        await self._persist_org(org, session=session)
        await record_audit_event(
            session,
            action="organization.created",
            resource_type="organization",
            resource_id=org.organization_id,
            user_id=self._to_uuid(user_id),
            details={"slug": org.slug},
        )
        return org

    async def update_organization(
        self,
        organization_id: str,
        payload: OrganizationUpdateRequest,
        *,
        user_id: str,
        user_role: str,
        session: AsyncSession | None = None,
    ) -> OrganizationSchema:
        org = self.assert_org_access(
            organization_id, user_id=user_id, user_role=user_role, require_admin=True
        )
        if payload.name is not None:
            org.name = payload.name
        if payload.description is not None:
            org.description = payload.description
        if payload.is_active is not None:
            org.is_active = payload.is_active
        if payload.settings is not None:
            org.settings = dict(payload.settings)
        if payload.usage_limits is not None:
            org.usage_limits = dict(payload.usage_limits)
        org.updated_at = datetime.now(timezone.utc).isoformat()
        await record_audit_event(
            session,
            action="organization.updated",
            resource_type="organization",
            resource_id=organization_id,
            user_id=self._to_uuid(user_id),
            details={"name": org.name},
        )
        return org

    def list_members(
        self,
        organization_id: str,
        *,
        user_id: str,
        user_role: str,
    ) -> list[OrganizationMemberSchema]:
        self.assert_org_access(organization_id, user_id=user_id, user_role=user_role)
        return list(self._members.get(organization_id, []))

    async def add_member(
        self,
        organization_id: str,
        payload: OrganizationMemberAddRequest,
        *,
        actor_user_id: str,
        actor_role: str,
        session: AsyncSession | None = None,
    ) -> OrganizationMemberSchema:
        self.assert_org_access(
            organization_id, user_id=actor_user_id, user_role=actor_role, require_admin=True
        )
        if payload.role not in VALID_ROLES:
            raise AgentHubError(f"Unsupported organization role '{payload.role}'.", status_code=422)
        members = self._members.setdefault(organization_id, [])
        if any(m.user_id == str(payload.user_id) for m in members):
            raise ConflictError("User is already a member of this organization.")
        member = OrganizationMemberSchema(
            organization_id=organization_id,
            user_id=str(payload.user_id),
            role=payload.role,
            invited_by_user_id=str(actor_user_id),
        )
        members.append(member)
        await record_audit_event(
            session,
            action="organization.member.added",
            resource_type="organization_member",
            resource_id=member.member_id,
            user_id=self._to_uuid(actor_user_id),
            details={"organization_id": organization_id, "target_user_id": payload.user_id, "role": payload.role},
        )
        return member

    async def update_member_role(
        self,
        organization_id: str,
        member_id: str,
        payload: OrganizationMemberUpdateRequest,
        *,
        actor_user_id: str,
        actor_role: str,
        session: AsyncSession | None = None,
    ) -> OrganizationMemberSchema:
        self.assert_org_access(
            organization_id, user_id=actor_user_id, user_role=actor_role, require_admin=True
        )
        if payload.role not in VALID_ROLES:
            raise AgentHubError(f"Unsupported organization role '{payload.role}'.", status_code=422)
        for m in self._members.get(organization_id, []):
            if m.member_id == member_id or m.user_id == member_id:
                m.role = payload.role
                await record_audit_event(
                    session,
                    action="organization.member.role_updated",
                    resource_type="organization_member",
                    resource_id=m.member_id,
                    user_id=self._to_uuid(actor_user_id),
                    details={"role": payload.role},
                )
                return m
        raise AgentHubError("Organization member not found.", code="MEMBER_NOT_FOUND", status_code=404)

    async def remove_member(
        self,
        organization_id: str,
        member_id: str,
        *,
        actor_user_id: str,
        actor_role: str,
        session: AsyncSession | None = None,
    ) -> None:
        self.assert_org_access(
            organization_id, user_id=actor_user_id, user_role=actor_role, require_admin=True
        )
        members = self._members.get(organization_id, [])
        remaining = [m for m in members if m.member_id != member_id and m.user_id != member_id]
        if len(remaining) == len(members):
            raise AgentHubError("Organization member not found.", code="MEMBER_NOT_FOUND", status_code=404)
        self._members[organization_id] = remaining
        await record_audit_event(
            session,
            action="organization.member.removed",
            resource_type="organization_member",
            resource_id=member_id,
            user_id=self._to_uuid(actor_user_id),
        )

    @staticmethod
    def _to_uuid(val: str | None) -> UUID | None:
        if not val:
            return None
        try:
            return UUID(str(val))
        except ValueError:
            return None

    async def _persist_org(self, org: OrganizationSchema, *, session: AsyncSession | None) -> None:
        if session is None:
            return
        try:
            row = Organization(
                id=UUID(org.organization_id),
                name=org.name,
                slug=org.slug,
                description=org.description,
                plan_tier=org.plan_tier,
                is_active=org.is_active,
                settings=org.settings,
                usage_limits=org.usage_limits,
                created_by_user_id=self._to_uuid(org.created_by_user_id),
            )
            session.add(row)
            await session.flush()
            if org.created_by_user_id:
                uid = self._to_uuid(org.created_by_user_id)
                if uid:
                    session.add(
                        OrganizationMember(
                            organization_id=row.id,
                            user_id=uid,
                            role="org_admin",
                            invited_by_user_id=uid,
                        )
                    )
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass


organization_service = OrganizationService()
