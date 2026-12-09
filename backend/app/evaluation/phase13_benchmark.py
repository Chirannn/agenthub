"""Phase 13 Universal Reasoning Engine Repeatable Evaluation Benchmark."""

from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from app.evaluation.ai_quality_eval import EvalCaseResult, EvalSuiteReport, ai_quality_eval
from app.integrations.ai.base import AIMessage
from app.nlp.nlu import nlu_service
from app.reasoning.answer_verifier import answer_verifier
from app.reasoning.computation import computation_engine
from app.reasoning.universal_engine import UniversalReasoningEngine


@dataclass(slots=True)
class Phase13BenchmarkCase:
    case_id: str
    category: str
    prompt: str
    expected_strategy: str
    history: list[AIMessage] = field(default_factory=list)
    has_images: bool = False


_BENCHMARK_CASES: list[Phase13BenchmarkCase] = [
    Phase13BenchmarkCase("bench_general", "general_knowledge", "Explain how the internet works.", "direct"),
    Phase13BenchmarkCase(
        "bench_followup",
        "follow_up",
        "How is it different from deep learning?",
        "direct",
        history=[
            AIMessage(role="user", content="What is machine learning?"),
            AIMessage(role="assistant", content="Machine learning is a subset of AI that learns from data."),
        ],
    ),
    Phase13BenchmarkCase("bench_math_quad", "mathematics", "Solve x^2 - 5x + 6 = 0 and verify.", "mathematical"),
    Phase13BenchmarkCase("bench_math_calc", "mathematics", "Find the derivative of x^3 + 2x.", "mathematical"),
    Phase13BenchmarkCase(
        "bench_logic",
        "logical_reasoning",
        "If all A are B and some B are C, compare whether all A are necessarily C.",
        "logical",
    ),
    Phase13BenchmarkCase(
        "bench_science",
        "scientific_reasoning",
        "Explain the greenhouse effect and distinguish established facts from uncertainties.",
        "scientific",
    ),
    Phase13BenchmarkCase(
        "bench_prog",
        "programming",
        "Find and fix the bug in this Python function: def add(a, b): return a - b",
        "programming",
    ),
    Phase13BenchmarkCase(
        "bench_research",
        "research",
        "Compare current developments in WebAssembly 2026 using reliable sources.",
        "research",
    ),
    Phase13BenchmarkCase(
        "bench_multistep",
        "multi_step",
        "What is cloud computing? Compare IaaS, PaaS, and SaaS. Give one example of each.",
        "multi_step",
    ),
    Phase13BenchmarkCase(
        "bench_vision",
        "image_understanding",
        "Explain this uploaded technical diagram.",
        "multimodal",
        has_images=True,
    ),
]


def run_phase13_offline_benchmark() -> EvalSuiteReport:
    """Measure strategy selection, deterministic math, and answer verification across benchmark categories."""
    results: list[EvalCaseResult] = []

    for case in _BENCHMARK_CASES:
        t0 = perf_counter()
        nlu = nlu_service.heuristic_analyze(case.prompt, history=case.history, has_images=case.has_images)
        comp = None if case.has_images else computation_engine.solve_equation_or_expression(case.prompt)
        strategy = UniversalReasoningEngine.select_strategy(
            case.prompt,
            nlu=nlu,
            has_images=case.has_images,
            computation=comp,
        )
        lat = (perf_counter() - t0) * 1000
        passed = strategy == case.expected_strategy
        if case.category == "mathematics":
            passed = passed and comp is not None and comp.handled and comp.verified
        results.append(
            EvalCaseResult(
                case_id=case.case_id,
                category=case.category,
                passed=passed,
                score=1.0 if passed else 0.0,
                latency_ms=lat,
                details={
                    "selected_strategy": strategy,
                    "expected_strategy": case.expected_strategy,
                    "math_verified": comp.verified if comp else None,
                },
            )
        )

    # Answer verifier benchmark check
    t0 = perf_counter()
    quad = computation_engine.solve_equation_or_expression("x^2 - 5x + 6 = 0")
    ver = answer_verifier.verify(
        user_prompt="Solve x^2 - 5x + 6 = 0",
        answer_text="The solutions are x = 2 and x = 3.",
        computation=quad,
    )
    results.append(
        EvalCaseResult(
            case_id="bench_verifier_math",
            category="answer_verification",
            passed=ver.passed and ver.math_verified is True,
            score=ver.quality_score,
            latency_ms=(perf_counter() - t0) * 1000,
            details=ver.to_dict(),
        )
    )

    return ai_quality_eval._summarize("phase13_universal_reasoning_benchmark", results)
