"""Self-Evaluation REST API endpoints."""

from fastapi import APIRouter, Depends, Query, status

from app.api.v1.endpoints.auth import get_current_user
from app.core.exceptions import AgentHubError
from app.platform.rbac import is_admin_role
from app.reasoning.evaluator import self_evaluation_engine
from app.reasoning.schemas import EvaluationResult

router = APIRouter(prefix="/evaluations", tags=["Self-Evaluation"])


@router.get("", response_model=list[EvaluationResult], summary="List task and subtask evaluations")
async def list_evaluations(
    task_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
) -> list[EvaluationResult]:
    """Return structured self-evaluations scoped to the authenticated user (or all for admins)."""
    is_admin = is_admin_role(getattr(current_user, "role", None))
    user_filter = None if is_admin else str(current_user.id)
    return self_evaluation_engine.list_evaluations(user_id=user_filter, task_id=task_id, limit=limit)


@router.get("/{evaluation_id}", response_model=EvaluationResult, summary="Get evaluation details")
async def get_evaluation(
    evaluation_id: str,
    current_user=Depends(get_current_user),
) -> EvaluationResult:
    """Return a single evaluation record if authorized."""
    is_admin = is_admin_role(getattr(current_user, "role", None))
    user_filter = None if is_admin else str(current_user.id)
    item = self_evaluation_engine.get_evaluation(evaluation_id, user_id=user_filter)
    if item is None:
        raise AgentHubError(
            f"Evaluation '{evaluation_id}' not found.",
            code="EVALUATION_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return item
