"""Multi-Tenant Organization & Member Management REST API endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.database.session import get_db_session
from app.platform.organizations import (
    OrganizationCreateRequest,
    OrganizationMemberAddRequest,
    OrganizationMemberSchema,
    OrganizationMemberUpdateRequest,
    OrganizationSchema,
    OrganizationUpdateRequest,
    organization_service,
)

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get("", response_model=list[OrganizationSchema], summary="List organizations accessible to user")
async def list_organizations(
    current_user=Depends(get_current_user),
) -> list[OrganizationSchema]:
    return organization_service.list_organizations(
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
    )


@router.post("", response_model=OrganizationSchema, status_code=status.HTTP_201_CREATED, summary="Create organization")
async def create_organization(
    payload: OrganizationCreateRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationSchema:
    return await organization_service.create_organization(
        payload,
        user_id=str(current_user.id),
        session=session,
    )


@router.get("/{organization_id}", response_model=OrganizationSchema, summary="Get organization details")
async def get_organization(
    organization_id: str,
    current_user=Depends(get_current_user),
) -> OrganizationSchema:
    return organization_service.assert_org_access(
        organization_id,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
    )


@router.patch("/{organization_id}", response_model=OrganizationSchema, summary="Update organization settings")
async def update_organization(
    organization_id: str,
    payload: OrganizationUpdateRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationSchema:
    return await organization_service.update_organization(
        organization_id,
        payload,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )


@router.get("/{organization_id}/members", response_model=list[OrganizationMemberSchema])
async def list_organization_members(
    organization_id: str,
    current_user=Depends(get_current_user),
) -> list[OrganizationMemberSchema]:
    return organization_service.list_members(
        organization_id,
        user_id=str(current_user.id),
        user_role=getattr(current_user, "role", "standard_user"),
    )


@router.post(
    "/{organization_id}/members",
    response_model=OrganizationMemberSchema,
    status_code=status.HTTP_201_CREATED,
)
async def add_organization_member(
    organization_id: str,
    payload: OrganizationMemberAddRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationMemberSchema:
    return await organization_service.add_member(
        organization_id,
        payload,
        actor_user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )


@router.patch("/{organization_id}/members/{member_id}", response_model=OrganizationMemberSchema)
async def update_organization_member(
    organization_id: str,
    member_id: str,
    payload: OrganizationMemberUpdateRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationMemberSchema:
    return await organization_service.update_member_role(
        organization_id,
        member_id,
        payload,
        actor_user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )


@router.delete("/{organization_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_organization_member(
    organization_id: str,
    member_id: str,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await organization_service.remove_member(
        organization_id,
        member_id,
        actor_user_id=str(current_user.id),
        actor_role=getattr(current_user, "role", "standard_user"),
        session=session,
    )
