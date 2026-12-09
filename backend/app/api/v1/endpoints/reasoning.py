"""Advanced Reasoning REST API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user, get_optional_current_user
from app.core.exceptions import AgentHubError
from app.database.session import get_db_session
from app.orchestration.engine import get_orchestration_engine
from app.reasoning.engine import reasoning_engine
from app.reasoning.schemas import (
    ReasoningAnalyzeRequest,
    ReasoningPlanRequest,
    ReasoningTraceSummary,
)

router = APIRouter(prefix="/reasoning", tags=["Advanced Reasoning"])


@router.post("/analyze", summary="Analyze objective, complexity, risks, and missing details")
async def analyze_objective(
    payload: ReasoningAnalyzeRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Analyze a request with optional Memory context without exposing raw chain-of-thought."""
    user_id = str(current_user.id)
    analysis, memories = await reasoning_engine.analyze_request(
        payload.prompt,
        user_id=user_id,
        conversation_id=payload.conversation_id,
        project_key=payload.project_key,
        constraints=payload.constraints,
        permissions=payload.permissions,
        use_memory=payload.use_memory,
        session=session,
    )
    return {
        "analysis": analysis.model_dump(),
        "memory_context_count": len(memories),
    }


@router.post("/plan", summary="Generate an adaptive execution plan")
async def generate_reasoning_plan(
    payload: ReasoningPlanRequest,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Produce a complexity-aware, capability-routed execution plan."""
    user_id = str(current_user.id)
    analysis, plan = await reasoning_engine.generate_plan(
        payload.prompt,
        user_id=user_id,
        task_id=payload.task_id,
        conversation_id=payload.conversation_id,
        project_key=payload.project_key,
        constraints=payload.constraints,
        permissions=payload.permissions,
        use_memory=payload.use_memory,
        max_retries=payload.max_retries,
        max_iterations=payload.max_iterations,
        session=session,
    )
    return {
        "analysis": analysis.model_dump(),
        "plan": plan.model_dump(),
    }


@router.get("/tasks/{task_id}", response_model=ReasoningTraceSummary, summary="Inspect task reasoning summary")
async def get_task_reasoning(
    task_id: str,
    current_user=Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ReasoningTraceSummary:
    """Return structured reasoning decisions, assumptions, and evaluations for a user's task."""
    user_id = str(current_user.id)
    trace = reasoning_engine.get_task_reasoning(task_id, user_id=user_id)
    if trace is not None:
        return trace

    # Fall back to workflow state if task exists without an in-memory ReasoningTraceSummary
    state = await get_orchestration_engine().get_task(task_id, user_id=user_id, session=session)
    if state.get("reasoning_analysis"):
        from app.reasoning.schemas import TaskAnalysisResult

        analysis = TaskAnalysisResult.model_validate(state["reasoning_analysis"])
        return ReasoningTraceSummary(
            task_id=task_id,
            user_id=user_id,
            session_id=analysis.session_id,
            analysis=analysis,
            decisions=list(analysis.decisions),
            assumptions=list(analysis.assumptions),
            evidence_summary=[],
        )
    raise AgentHubError(
        f"Reasoning trace for task '{task_id}' not found.",
        code="REASONING_NOT_FOUND",
        status_code=status.HTTP_404_NOT_FOUND,
    )


@router.get("/modes", summary="List supported Universal Reasoning Engine modes")
async def list_reasoning_modes() -> list[dict]:
    """Return available reasoning modes and their behavior."""
    return [
        {
            "id": "fast",
            "label": "Fast",
            "description": "Low-latency direct reasoning for simple questions, definitions, and quick follow-ups.",
        },
        {
            "id": "balanced",
            "label": "Balanced",
            "description": "Default mode combining full context, deterministic math/code checks, and verification.",
        },
        {
            "id": "deep",
            "label": "Deep",
            "description": "Higher-capability reasoning with tool use, multi-step checks, and bounded verification repair.",
        },
    ]


@router.post("/solve", summary="Solve a request using the Universal Reasoning Engine")
async def solve_with_ure(
    payload: dict,
    current_user=Depends(get_optional_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """Invoke the centralized Universal Reasoning Engine directly."""
    from app.reasoning.universal_engine import universal_reasoning_engine

    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        raise AgentHubError("Prompt is required.", code="INVALID_REQUEST", status_code=400)
    user_id = str(current_user.id) if current_user else "guest"
    mode = payload.get("reasoning_mode", "balanced")
    if mode not in ("fast", "balanced", "deep"):
        mode = "balanced"
    res = await universal_reasoning_engine.solve(
        prompt=prompt,
        user_id=user_id,
        reasoning_mode=mode,
        conversation_id=payload.get("conversation_id"),
        image_ids=payload.get("image_ids") or [],
        document_text=payload.get("document_text"),
        response_style=payload.get("response_style"),
        allow_web_search=bool(payload.get("allow_web_search", False)),
        allow_code_exec=bool(payload.get("allow_code_exec", False)),
        provider=payload.get("provider"),
        model=payload.get("model"),
        session=session,
    )
    return res.to_dict()
