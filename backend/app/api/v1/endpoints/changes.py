"""Controlled Change Management & Rollback REST API endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user, require_roles
from app.core.exceptions import AgentHubError
from app.database.session import get_db_session
from app.improvement.manager import self_improvement_manager
from app.improvement.schemas import ChangeDecisionRequest, ImprovementProposalSchema

router = APIRouter(prefix="/changes", tags=["Change Management"])


@router.get("", response_model=list[ImprovementProposalSchema], summary="List tracked change proposals")
async def list_changes(
    current_user=Depends(get_current_user),
) -> list[ImprovementProposalSchema]:
    """List all change proposals and their validation/approval/deployment status."""
    _ = current_user
    return self_improvement_manager.list_proposals()


@router.get("/{change_id}", response_model=ImprovementProposalSchema, summary="Get change details")
async def get_change(
    change_id: str,
    current_user=Depends(get_current_user),
) -> ImprovementProposalSchema:
    """Return details of a single tracked change."""
    _ = current_user
    item = self_improvement_manager.get_proposal(change_id)
    if item is None:
        raise AgentHubError(
            f"Change '{change_id}' not found.",
            code="CHANGE_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return item


@router.post("/{change_id}/deploy", response_model=ImprovementProposalSchema, summary="Deploy validated & approved change")
async def deploy_change(
    change_id: str,
    payload: ChangeDecisionRequest | None = None,
    current_user=Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ImprovementProposalSchema:
    """Authorize controlled deployment after passed sandbox validation and admin approval."""
    return await self_improvement_manager.deploy_change(
        change_id,
        deployed_by_user_id=str(current_user.id),
        comment=payload.comment if payload else None,
        session=session,
    )


@router.post("/{change_id}/rollback", response_model=ImprovementProposalSchema, summary="Rollback a deployed change")
async def rollback_change(
    change_id: str,
    payload: ChangeDecisionRequest | None = None,
    current_user=Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ImprovementProposalSchema:
    """Roll back a deployed change using its recorded pre-deployment snapshot (admin-only)."""
    return await self_improvement_manager.rollback_change(
        change_id,
        rolled_back_by_user_id=str(current_user.id),
        comment=payload.comment if payload else None,
        session=session,
    )
