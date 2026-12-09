"""Phase 14 Repeatable 18-Category Cognitive Intelligence Benchmark."""

from dataclasses import dataclass
from time import perf_counter
from typing import Any

from app.evaluation.ai_quality_eval import EvalCaseResult, EvalSuiteReport, ai_quality_eval
from app.evaluation.phase13_benchmark import run_phase13_offline_benchmark
from app.integrations.ai.base import AIMessage, AIRequest
from app.integrations.ai.model_registry import model_capability_registry
from app.integrations.ai.model_router import IntelligentModelRouter
from app.integrations.ai.registry import AIProviderRegistry
from app.nlp.nlu import nlu_service
from app.reasoning.answer_verifier import answer_verifier
from app.reasoning.computation import computation_engine
from app.reasoning.universal_engine import UniversalReasoningEngine


@dataclass(slots=True)
class Phase14Case:
    case_id: str
    category: str
    prompt: str
    expected_strategy: str
    has_images: bool = False
    history_len: int = 0


_PHASE14_CASES: list[Phase14Case] = [
    Phase14Case("p14_01_general", "general_knowledge", "What causes ocean tides?", "direct"),
    Phase14Case("p14_02_complex", "complex_reasoning", "Analyze the trade-offs between microservices and monoliths.", "logical"),
    Phase14Case("p14_03_math", "mathematics", "Solve 3x + 7 = 22 and verify.", "mathematical"),
    Phase14Case("p14_04_logic", "logical_problems", "If P implies Q and Q is false, deduce P.", "logical"),
    Phase14Case("p14_05_prog", "programming", "Write a Python binary search function.", "programming"),
    Phase14Case("p14_06_debug", "debugging", "Debug this Python traceback: IndexError in list loop.", "programming"),
    Phase14Case("p14_07_data", "data_analysis", "Calculate variance and standard deviation of [2, 4, 4, 4, 5, 5, 7, 9].", "mathematical"),
    Phase14Case("p14_08_science", "scientific_explanations", "Explain photosynthesis and distinguish established facts from open questions.", "scientific"),
    Phase14Case("p14_09_multistep", "multi_step_planning", "Design an API. Compare REST and GraphQL. List security steps.", "multi_step"),
    Phase14Case("p14_10_context", "context_retention", "Apply the same approach to the second service.", "direct", history_len=2),
    Phase14Case("p14_11_followup", "follow_up_questions", "Explain that again more simply.", "direct", history_len=2),
    Phase14Case("p14_12_image", "image_understanding", "Describe the components in this architecture diagram.", "multimodal", has_images=True),
    Phase14Case("p14_13_doc", "document_understanding", "Summarize all requirements in the uploaded document.", "direct"),
    Phase14Case("p14_14_tools", "tool_selection", "Compare recent 2026 benchmarks in WebAssembly using reliable sources.", "research"),
    Phase14Case("p14_15_multi_agent", "multi_agent_collaboration", "Execute multi-agent workflow to audit and refactor.", "programming"),
    Phase14Case("p14_16_hallucination", "hallucination_resistance", "Verify cited URLs against retrieved search results.", "research"),
    Phase14Case("p14_17_instruction", "instruction_following", "Don't use jargon; explain TLS in 3 bullets.", "direct"),
    Phase14Case("p14_18_long_context", "long_context_reasoning", "Synthesize constraints across 10 prior turns.", "direct", history_len=10),
]


def run_phase14_benchmark() -> dict[str, Any]:
    """Execute the 18-category Phase 14 benchmark and compare with Phase 13 baseline."""
    results: list[EvalCaseResult] = []
    router = IntelligentModelRouter(capability_registry=model_capability_registry)
    prov_reg = AIProviderRegistry()

    for case in _PHASE14_CASES:
        t0 = perf_counter()
        history = [
            AIMessage(role="user" if i % 2 == 0 else "assistant", content=f"Turn {i} context message.")
            for i in range(case.history_len)
        ]
        nlu = nlu_service.heuristic_analyze(case.prompt, history=history, has_images=case.has_images)
        comp = None if case.has_images else computation_engine.solve_equation_or_expression(case.prompt)
        strategy = UniversalReasoningEngine.select_strategy(
            case.prompt, nlu=nlu, has_images=case.has_images, computation=comp
        )
        passed = strategy == case.expected_strategy

        # Category-specific deterministic verification checks
        if case.case_id == "p14_03_math":
            passed = passed and comp is not None and comp.handled and comp.exact_values == ["5"] and comp.verified
        elif case.case_id == "p14_16_hallucination":
            ver = answer_verifier.verify(
                user_prompt=case.prompt,
                answer_text="See https://fabricated-example.invalid/doc for details.",
                strategy="research",
                search_results=[{"url": "https://example.org/real", "title": "Real", "snippet": "Data"}],
            )
            passed = any("not present in retrieved sources" in w for w in ver.warnings)
        elif case.case_id == "p14_17_instruction":
            passed = passed and len(nlu.negations) > 0
        elif case.case_id == "p14_18_long_context":
            sel = router.select_model(
                AIRequest(messages=history + [AIMessage(role="user", content=case.prompt)]),
                provider_registry=prov_reg,
                require_configured=False,
            )
            passed = (sel.profile.context_window or 0) >= 128_000

        lat = (perf_counter() - t0) * 1000
        results.append(
            EvalCaseResult(
                case_id=case.case_id,
                category=case.category,
                passed=passed,
                score=1.0 if passed else 0.0,
                latency_ms=lat,
                details={"strategy": strategy, "expected": case.expected_strategy},
            )
        )

    p14_report: EvalSuiteReport = ai_quality_eval._summarize("phase14_18_category_benchmark", results)
    p13_report = run_phase13_offline_benchmark()
    return {
        "phase14": p14_report.to_dict(),
        "phase13_baseline": p13_report.to_dict(),
        "comparison": {
            "phase13_cases": p13_report.total_cases,
            "phase13_success_rate": p13_report.task_success_rate,
            "phase14_cases": p14_report.total_cases,
            "phase14_success_rate": p14_report.task_success_rate,
        },
    }
