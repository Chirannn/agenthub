"""Phase 7 Advanced Reasoning & Self-Evaluation Engine exports."""

from app.reasoning.answer_verifier import AnswerQualityVerifier, AnswerVerificationReport, answer_verifier
from app.reasoning.computation import ComputationEngine, ComputationResult, computation_engine
from app.reasoning.confidence import ConfidenceScorer
from app.reasoning.critic import ReasoningCritic
from app.reasoning.decision_engine import ContextAwareDecisionEngine
from app.reasoning.decomposition import TaskDecomposer
from app.reasoning.engine import ReasoningEngine, reasoning_engine
from app.reasoning.evaluator import SelfEvaluationEngine, self_evaluation_engine
from app.reasoning.exceptions import (
    AmbiguousObjectiveError,
    AutonomyPolicyError,
    ImprovementSafetyError,
    ReasoningBudgetError,
    ReasoningError,
)
from app.reasoning.reflection import ReflectionEngine
from app.reasoning.strategy import StrategySelector
from app.reasoning.task_analyzer import TaskAnalyzer
from app.reasoning.universal_engine import (
    ReasoningMode,
    ReasoningStrategy,
    UniversalReasoningEngine,
    UniversalReasoningResult,
    universal_reasoning_engine,
)

__all__ = [
    "AmbiguousObjectiveError",
    "AnswerQualityVerifier",
    "AnswerVerificationReport",
    "AutonomyPolicyError",
    "ComputationEngine",
    "ComputationResult",
    "ConfidenceScorer",
    "ContextAwareDecisionEngine",
    "ImprovementSafetyError",
    "ReasoningBudgetError",
    "ReasoningCritic",
    "ReasoningEngine",
    "ReasoningError",
    "ReasoningMode",
    "ReasoningStrategy",
    "ReflectionEngine",
    "SelfEvaluationEngine",
    "StrategySelector",
    "TaskAnalyzer",
    "TaskDecomposer",
    "UniversalReasoningEngine",
    "UniversalReasoningResult",
    "answer_verifier",
    "computation_engine",
    "reasoning_engine",
    "self_evaluation_engine",
    "universal_reasoning_engine",
]
