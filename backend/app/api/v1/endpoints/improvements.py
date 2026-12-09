"""Controlled Self-Improvement REST API endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user, require_roles
from app.core.exceptions import AgentHubError
from app.database.session import get_db_session
from app.improvement.manager import self_improvement_manager
from app.improvement.schemas import (
    ChangeDecisionRequest,
    CreateProposalRequest,
    ImprovementProposalSchema,
)

router = APIRouter(prefix="/improvements", tags=["Self-Improvement"])


@router.get("", response_model=list[ImprovementProposalSchema], summary="List improvement proposals")
async def list_improvements(
    current_user=Depends(get_current_user),
) -> list[ImprovementProposalSchema]:
    """List all evidence-backed self-improvement proposals."""
    _ = current_user
    return self_improvement_manager.list_proposals()


@router.post("/analyze", response_model=list[ImprovementProposalSchema], summary="Analyze execution data and generate proposals")
async def analyze_and_propose_improvements(
    current_user=Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> list[ImprovementProposalSchema]:
    """Inspect real runtime telemetry and generate evidence-backed improvement proposals (admin-only)."""
    return await self_improvement_manager.analyze_and_propose(
        user_id=str(current_user.id),
        session=session,
    )


@router.post("", response_model=ImprovementProposalSchema, status_code=status.HTTP_201_CREATED, summary="Create improvement proposal")
async def create_improvement_proposal(
    payload: CreateProposalRequest,
    current_user=Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ImprovementProposalSchema:
    """Create a bounded improvement proposal after safety boundary checks (admin-only)."""
    return await self_improvement_manager.create_proposal(
        payload,
        user_id=str(current_user.id),
        session=session,
    )


@router.get("/{change_id}", response_model=ImprovementProposalSchema, summary="Get improvement proposal details")
async def get_improvement(
    change_id: str,
    current_user=Depends(get_current_user),
) -> ImprovementProposalSchema:
    """Return details, patches, validation report, and approval state for a proposal."""
    _ = current_user
    item = self_improvement_manager.get_proposal(change_id)
    if item is None:
        raise AgentHubError(
            f"Improvement proposal '{change_id}' not found.",
            code="PROPOSAL_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return item


@router.post("/{change_id}/validate", response_model=ImprovementProposalSchema, summary="Validate proposal in isolated sandbox")
async def validate_improvement(
    change_id: str,
    current_user=Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ImprovementProposalSchema:
    """Run regression checks for a proposal inside the isolated Python sandbox (admin-only)."""
    return await self_improvement_manager.validate_proposal(
        change_id,
        actor_user_id=str(current_user.id),
        session=session,
    )


@router.post("/{change_id}/approve", response_model=ImprovementProposalSchema, summary="Approve validated proposal")
async def approve_improvement(
    change_id: str,
    payload: ChangeDecisionRequest | None = None,
    current_user=Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ImprovementProposalSchema:
    """Approve a sandbox-validated improvement proposal (admin-only)."""
    return await self_improvement_manager.approve_proposal(
        change_id,
        decided_by_user_id=str(current_user.id),
        comment=payload.comment if payload else None,
        session=session,
    )


@router.post("/{change_id}/reject", response_model=ImprovementProposalSchema, summary="Reject improvement proposal")
async def reject_improvement(
    change_id: str,
    payload: ChangeDecisionRequest | None = None,
    current_user=Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db_session),
) -> ImprovementProposalSchema:
    """Reject a self-improvement proposal (admin-only)."""
    return await self_improvement_manager.reject_proposal(
        change_id,
        decided_by_user_id=str(current_user.id),
        comment=payload.comment if payload else None,
        session=session,
    )
