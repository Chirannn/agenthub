"""Input and structured output schemas for the Manager Agent."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class ManagerInput(AgentInputBase):
    """Validated input payload for Manager Agent coordination."""

    available_agents: list[str] = Field(
        default_factory=lambda: [
            "planner",
            "research",
            "analysis",
            "coding",
            "writing",
            "verification",
            "memory",
            "tools",
        ]
    )
    agent_outputs: dict[str, Any] = Field(default_factory=dict)


class DelegationStep(BaseModel):
    """Structured delegation assignment produced by the Manager Agent."""

    target_agent: str
    objective: str
    priority: int = Field(default=1, ge=1, le=10)
    depends_on: list[str] = Field(default_factory=list)


class ManagerOutput(BaseModel):
    """Structured coordination and synthesis output from the Manager Agent."""

    task_category: Literal[
        "research",
        "analysis",
        "coding",
        "writing",
        "planning",
        "verification",
        "memory",
        "tooling",
        "multi_agent_workflow",
        "information_retrieval",
        "data_analysis",
        "debugging",
        "document_generation",
        "project_development",
        "problem_solving",
        "multi_step_workflows",
        "external_tool_operations",
    ]
    summary: str
    selected_agents: list[str] = Field(default_factory=list)
    delegations: list[DelegationStep] = Field(default_factory=list)
    unresolved_gaps: list[str] = Field(default_factory=list)
    final_response: str
    ready_for_execution: bool = True

    # Phase 7 Intelligent Task Understanding fields (backward-compatible defaults)
    detailed_category: str = "multi_step_workflows"
    objective: str = ""
    expected_output: str = ""
    required_capabilities: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    required_permissions: list[str] = Field(default_factory=list)
    completion_criteria: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
