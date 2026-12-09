"""Repeatable AI Quality Evaluation Framework for NLP, Vision, OCR, Image Processing & Routing."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import perf_counter
from typing import Any

from app.integrations.ai.base import AIMessage, AIRequest
from app.integrations.ai.model_registry import model_capability_registry
from app.integrations.ai.model_router import IntelligentModelRouter
from app.integrations.ai.registry import AIProviderRegistry
from app.integrations.ai.schemas import AIContentPart
from app.nlp.nlu import nlu_service
from app.nlp.quality import response_quality_evaluator
from app.vision.image_processing import image_processing_service
from app.vision.ocr import ocr_service
from app.vision.storage import image_store


@dataclass(slots=True)
class EvalCaseResult:
    """Measured outcome of a single evaluation case (never fabricated)."""

    case_id: str
    category: str
    passed: bool
    score: float
    latency_ms: float
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "category": self.category,
            "passed": self.passed,
            "score": round(self.score, 4),
            "latency_ms": round(self.latency_ms, 2),
            "details": self.details,
            "error": self.error,
        }


@dataclass(slots=True)
class EvalSuiteReport:
    """Aggregated evaluation report recording configuration and measured metrics."""

    suite_name: str
    total_cases: int
    passed_cases: int
    failed_cases: int
    task_success_rate: float
    average_score: float
    average_latency_ms: float
    results: list[EvalCaseResult] = field(default_factory=list)
    recorded_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite_name": self.suite_name,
            "total_cases": self.total_cases,
            "passed_cases": self.passed_cases,
            "failed_cases": self.failed_cases,
            "task_success_rate": round(self.task_success_rate, 4),
            "average_score": round(self.average_score, 4),
            "average_latency_ms": round(self.average_latency_ms, 2),
            "recorded_at": self.recorded_at,
            "results": [r.to_dict() for r in self.results],
        }


class AIQualityEvaluationFramework:
    """Runs repeatable offline & live evaluations across NLP, OCR, Image Processing, and Model Routing."""

    @staticmethod
    def evaluate_nlu_and_routing() -> EvalSuiteReport:
        """Evaluate NLU intent/constraint/follow-up extraction and capability-aware model routing."""
        results: list[EvalCaseResult] = []
        router = IntelligentModelRouter(capability_registry=model_capability_registry)
        prov_reg = AIProviderRegistry()

        nlu_cases = [
            ("nlp_basic", "Explain artificial intelligence in simple language.", [], False, "direct", "text"),
            (
                "nlp_followup",
                "Make it shorter.",
                [AIMessage(role="user", content="Summarize ML"), AIMessage(role="assistant", content="ML is...")],
                False,
                "direct",
                "text",
            ),
            (
                "nlp_negation",
                "Don't change the design, just fix the functionality.",
                [],
                False,
                "direct",
                "text",
            ),
            (
                "nlp_coding",
                "Write a Python function to parse CSV files.",
                [],
                False,
                "direct",
                "coding",
            ),
            (
                "nlp_vision_route",
                "Describe everything you can identify in this image.",
                [],
                True,
                "multimodal",
                "vision",
            ),
            (
                "nlp_ocr_route",
                "Extract the text from this screenshot.",
                [],
                True,
                "multimodal",
                "ocr",
            ),
        ]

        for cid, prompt, hist, has_img, exp_mode, exp_cap in nlu_cases:
            t0 = perf_counter()
            analysis = nlu_service.heuristic_analyze(prompt, history=hist, has_images=has_img)
            lat = (perf_counter() - t0) * 1000
            ok = analysis.execution_mode == exp_mode and not analysis.requires_clarification
            if cid == "nlp_negation":
                ok = ok and len(analysis.negations) > 0
            if cid == "nlp_followup":
                ok = ok and analysis.is_follow_up
            results.append(
                EvalCaseResult(
                    case_id=cid,
                    category="nlu",
                    passed=ok,
                    score=1.0 if ok else 0.0,
                    latency_ms=lat,
                    details={"mode": analysis.execution_mode, "caps": analysis.required_capabilities, "exp_cap": exp_cap},
                )
            )

        # Routing accuracy checks (offline capability validation with require_configured=False)
        routing_cases = [
            ("route_text", AIRequest(messages=[AIMessage(role="user", content="Hello")]), "text"),
            (
                "route_vision",
                AIRequest(
                    messages=[
                        AIMessage(
                            role="user",
                            content="What is this?",
                            parts=[AIContentPart(type="image_base64", mime_type="image/png", data_base64="AAAA")],
                        )
                    ]
                ),
                "vision",
            ),
            ("route_coding", AIRequest(messages=[AIMessage(role="user", content="Code")], task_category="coding"), "coding"),
        ]
        for cid, req, cap in routing_cases:
            t0 = perf_counter()
            sel = router.select_model(req, provider_registry=prov_reg, require_configured=False)
            lat = (perf_counter() - t0) * 1000
            ok = sel.profile.supports_capability(cap)
            results.append(
                EvalCaseResult(
                    case_id=cid,
                    category="model_routing",
                    passed=ok,
                    score=1.0 if ok else 0.0,
                    latency_ms=lat,
                    details={"provider": sel.provider_slug, "model": sel.model_id, "required": cap},
                )
            )

        # Quality evaluator check
        t0 = perf_counter()
        qres = response_quality_evaluator.evaluate(
            user_prompt="Explain AI",
            response_text="<think>secret</think>Artificial intelligence is the simulation of human intelligence.",
        )
        sanitized = response_quality_evaluator.sanitize_output("<think>secret</think>Artificial intelligence.")
        q_ok = qres.passed and "<think>" not in sanitized
        results.append(
            EvalCaseResult(
                case_id="quality_no_cot_leak",
                category="quality_control",
                passed=q_ok,
                score=qres.score if q_ok else 0.0,
                latency_ms=(perf_counter() - t0) * 1000,
                details=qres.to_dict(),
            )
        )

        return AIQualityEvaluationFramework._summarize("nlu_routing_quality", results)

    @staticmethod
    def evaluate_ocr_and_image_processing(sample_png_bytes: bytes, *, expected_text: str, user_id: str = "eval-user") -> EvalSuiteReport:
        """Evaluate real OCR accuracy and deterministic image processing against ground truth."""
        results: list[EvalCaseResult] = []
        rec = image_store.save_image(sample_png_bytes, user_id=user_id, filename="eval_sample.png")
        try:
            # 1. OCR against ground truth
            t0 = perf_counter()
            ocr_res = ocr_service.extract_text(rec.image_id, user_id=user_id)
            lat = (perf_counter() - t0) * 1000
            extracted_norm = " ".join(ocr_res.extracted_text.lower().split())
            expected_tokens = [tok for tok in expected_text.lower().split() if len(tok) >= 3]
            matched = sum(1 for tok in expected_tokens if tok in extracted_norm)
            recall = matched / len(expected_tokens) if expected_tokens else 0.0
            results.append(
                EvalCaseResult(
                    case_id="ocr_ground_truth",
                    category="ocr",
                    passed=recall >= 0.7,
                    score=recall,
                    latency_ms=lat,
                    details={"extracted": ocr_res.extracted_text, "expected": expected_text, "recall": recall},
                )
            )

            # 2. Deterministic resize 800x600
            t0 = perf_counter()
            resized = image_processing_service.process(
                rec.image_id,
                user_id=user_id,
                operation="resize",
                params={"width": 800, "height": 600},
            )
            lat = (perf_counter() - t0) * 1000
            r_ok = resized.output_record.width == 800 and resized.output_record.height == 600
            results.append(
                EvalCaseResult(
                    case_id="img_resize_800x600",
                    category="image_processing",
                    passed=r_ok,
                    score=1.0 if r_ok else 0.0,
                    latency_ms=lat,
                    details={"width": resized.output_record.width, "height": resized.output_record.height},
                )
            )
            image_store.delete_image(resized.output_record.image_id, user_id=user_id)
        finally:
            image_store.delete_image(rec.image_id, user_id=user_id)

        return AIQualityEvaluationFramework._summarize("ocr_and_image_processing", results)

    @staticmethod
    def _summarize(suite_name: str, results: list[EvalCaseResult]) -> EvalSuiteReport:
        total = len(results)
        passed = sum(1 for r in results if r.passed)
        avg_score = sum(r.score for r in results) / total if total else 0.0
        avg_lat = sum(r.latency_ms for r in results) / total if total else 0.0
        return EvalSuiteReport(
            suite_name=suite_name,
            total_cases=total,
            passed_cases=passed,
            failed_cases=total - passed,
            task_success_rate=passed / total if total else 0.0,
            average_score=avg_score,
            average_latency_ms=avg_lat,
            results=results,
        )


ai_quality_eval = AIQualityEvaluationFramework()
