"""Input and structured DAG plan schemas for the Planner Agent."""

from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class PlannerInput(AgentInputBase):
    """Validated input payload for the Planner Agent."""

    constraints: list[str] = Field(default_factory=list)


class PlannedSubtask(BaseModel):
    """Single step in an executable multi-agent plan."""

    step_id: str
    title: str
    assigned_agent: Literal[
        "research",
        "analysis",
        "coding",
        "writing",
        "verification",
        "memory",
        "tools",
    ]
    instructions: str
    depends_on: list[str] = Field(default_factory=list)
    parallel_group: int = Field(default=1, ge=1)
    completion_criteria: str
    expected_output: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExecutionPlanOutput(BaseModel):
    """Structured execution plan produced by the Planner Agent."""

    plan_id: str = Field(default_factory=lambda: str(uuid4()))
    objective: str
    complexity: Literal["low", "medium", "high"]
    execution_strategy: str = "targeted_pipeline"
    subtasks: list[PlannedSubtask] = Field(min_length=1)
    expected_outputs: list[str] = Field(default_factory=list)
    overall_completion_criteria: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    risk_assessment: dict[str, Any] = Field(default_factory=dict)
    retry_limits: dict[str, int] = Field(default_factory=lambda: {"max_retries": 2, "max_iterations": 8})
