"""Execution strategy selection mapping task complexity & risk to bounded profiles."""

from app.reasoning.schemas import RiskLevel, StrategySelection, TaskAnalysisResult


class StrategySelector:
    """Selects optimal execution strategy and bounded iteration/retry limits."""

    def select(
        self,
        analysis: TaskAnalysisResult,
        *,
        max_retries: int = 2,
        max_iterations: int = 8,
    ) -> StrategySelection:
        complexity = analysis.complexity
        risk: RiskLevel = analysis.risk_level

        if complexity == "low" and analysis.task_category not in ("project_development", "multi_step_workflows"):
            return StrategySelection(
                strategy_name="direct_execution",
                complexity="low",
                parallelism=1,
                max_retries=min(1, max_retries),
                max_iterations=min(4, max_iterations),
                verification_depth="light",
                risk_level=risk,
                rationale="Low-complexity request suited for fast single-specialist execution with light check.",
                fallback_strategy="escalate_to_targeted_pipeline",
            )

        if complexity == "medium":
            return StrategySelection(
                strategy_name="targeted_pipeline",
                complexity="medium",
                parallelism=2,
                max_retries=min(2, max_retries),
                max_iterations=min(6, max_iterations),
                verification_depth="standard",
                risk_level=risk,
                rationale="Medium-complexity request uses a focused 2-3 step specialist pipeline and verification.",
                fallback_strategy="replan_with_alternative_agents",
            )

        return StrategySelection(
            strategy_name="multi_agent_dag",
            complexity="high",
            parallelism=3,
            max_retries=max_retries,
            max_iterations=max_iterations,
            verification_depth="rigorous",
            risk_level=risk,
            rationale=(
                "High-complexity objective requires dependency-aware multi-agent DAG execution, "
                "parallel waves, intermediate verification, and bounded revision."
            ),
            fallback_strategy="adaptive_replan_preserving_completed_steps",
        )
