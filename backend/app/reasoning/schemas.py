"""Pydantic v2 contracts for the Phase 7 Advanced Reasoning & Self-Evaluation Engine."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

TaskCategory = Literal[
    "information_retrieval",
    "research",
    "data_analysis",
    "coding",
    "debugging",
    "document_generation",
    "project_development",
    "planning",
    "problem_solving",
    "multi_step_workflows",
    "external_tool_operations",
]

ComplexityLevel = Literal["low", "medium", "high"]
RiskLevel = Literal["low", "medium", "high"]
StrategyName = Literal["direct_execution", "targeted_pipeline", "multi_agent_dag"]


class TaskAnalysisResult(BaseModel):
    """Structured task understanding output (never raw private chain-of-thought)."""

    session_id: str = Field(default_factory=lambda: str(uuid4()))
    objective: str
    problem_statement: str
    task_category: TaskCategory
    legacy_category: str = "multi_agent_workflow"
    complexity: ComplexityLevel
    expected_output: str
    required_capabilities: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    risk_level: RiskLevel = "low"
    required_permissions: list[str] = Field(default_factory=list)
    completion_criteria: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    ready_for_execution: bool = True
    confidence_score: float = Field(default=0.75, ge=0.0, le=1.0)


class StrategySelection(BaseModel):
    """Execution strategy and bounded resource profile selected for a task."""

    strategy_name: StrategyName
    complexity: ComplexityLevel
    parallelism: int = Field(default=1, ge=1, le=6)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_iterations: int = Field(default=8, ge=1, le=20)
    verification_depth: Literal["light", "standard", "rigorous"] = "standard"
    risk_level: RiskLevel = "low"
    rationale: str
    fallback_strategy: str = "replan_or_graceful_failure"


class SubtaskBlueprint(BaseModel):
    """Planned subtask inside an adaptive reasoning plan."""

    step_id: str
    title: str
    assigned_agent: str
    instructions: str
    depends_on: list[str] = Field(default_factory=list)
    parallel_group: int = Field(default=1, ge=1)
    expected_output: str = ""
    completion_criteria: str = ""
    status: str = "pending"
    metadata: dict[str, Any] = Field(default_factory=dict)


class DecomposedPlan(BaseModel):
    """Complete adaptive execution plan produced or adapted by the Reasoning Engine."""

    plan_id: str = Field(default_factory=lambda: str(uuid4()))
    objective: str
    complexity: ComplexityLevel
    execution_strategy: StrategySelection
    subtasks: list[SubtaskBlueprint] = Field(min_length=1)
    assigned_agents: list[str] = Field(default_factory=list)
    dependencies: dict[str, list[str]] = Field(default_factory=dict)
    expected_outputs: list[str] = Field(default_factory=list)
    completion_criteria: list[str] = Field(default_factory=list)
    risk_assessment: dict[str, Any] = Field(default_factory=dict)
    retry_limits: dict[str, int] = Field(default_factory=dict)
    replan_reason: str | None = None
    preserved_steps: list[str] = Field(default_factory=list)


class EvaluationCriteriaWeights(BaseModel):
    """Configurable weights for deterministic + structured quality & confidence scoring."""

    correctness: float = Field(default=0.25, ge=0.0, le=1.0)
    completeness: float = Field(default=0.20, ge=0.0, le=1.0)
    relevance: float = Field(default=0.15, ge=0.0, le=1.0)
    consistency: float = Field(default=0.10, ge=0.0, le=1.0)
    requirement_coverage: float = Field(default=0.15, ge=0.0, le=1.0)
    source_reliability: float = Field(default=0.05, ge=0.0, le=1.0)
    tool_execution_success: float = Field(default=0.05, ge=0.0, le=1.0)
    output_quality: float = Field(default=0.05, ge=0.0, le=1.0)


class EvaluationResult(BaseModel):
    """Structured self-evaluation output for a task or subtask."""

    evaluation_id: str = Field(default_factory=lambda: str(uuid4()))
    task_id: str
    subtask_step_id: str | None = None
    user_id: str | None = None
    evaluation_status: Literal["PASS", "PASS_WITH_WARNINGS", "NEEDS_REVISION", "FAIL"]
    quality_score: float = Field(ge=0.0, le=1.0)
    confidence_score: float = Field(ge=0.0, le=1.0)
    criteria_scores: dict[str, float] = Field(default_factory=dict)
    passed_criteria: list[str] = Field(default_factory=list)
    failed_criteria: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
    evidence_summary: list[str] = Field(default_factory=list)
    confidence_note: str = (
        "Confidence score reflects observable criterion coverage and evidence strength, not proof of correctness."
    )
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class CritiqueReport(BaseModel):
    """Critic findings highlighting contradictions, gaps, or unverified claims."""

    has_issues: bool = False
    contradictions: list[str] = Field(default_factory=list)
    incomplete_items: list[str] = Field(default_factory=list)
    unverified_claims: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)


class ReflectionOutput(BaseModel):
    """Bounded reflection cycle decision."""

    should_revise: bool = False
    revision_reason: str | None = None
    recommended_fixes: list[str] = Field(default_factory=list)
    target_agents: list[str] = Field(default_factory=list)
    acceptable_as_is: bool = True


class ReasoningTraceSummary(BaseModel):
    """Auditable reasoning trace stored per task (decisions, assumptions, evidence)."""

    task_id: str
    user_id: str | None = None
    session_id: str
    analysis: TaskAnalysisResult
    plan: DecomposedPlan | None = None
    decisions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    evidence_summary: list[str] = Field(default_factory=list)
    memory_context_used: list[dict[str, Any]] = Field(default_factory=list)
    evaluations: list[EvaluationResult] = Field(default_factory=list)
    reflection_history: list[ReflectionOutput] = Field(default_factory=list)
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ReasoningAnalyzeRequest(BaseModel):
    """API request for POST /api/v1/reasoning/analyze."""

    prompt: str = Field(min_length=2, max_length=100000)
    constraints: list[str] = Field(default_factory=list)
    conversation_id: str | None = None
    project_key: str | None = None
    use_memory: bool = True
    permissions: dict[str, Any] = Field(default_factory=dict)


class ReasoningPlanRequest(BaseModel):
    """API request for POST /api/v1/reasoning/plan."""

    prompt: str = Field(min_length=2, max_length=100000)
    task_id: str | None = None
    constraints: list[str] = Field(default_factory=list)
    conversation_id: str | None = None
    project_key: str | None = None
    use_memory: bool = True
    permissions: dict[str, Any] = Field(default_factory=dict)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_iterations: int = Field(default=8, ge=1, le=20)
