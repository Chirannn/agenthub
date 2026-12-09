"""Bounded Multi-Model Collaborative Reasoning for genuinely difficult tasks."""

import asyncio
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.ai.base import AIMessage, AIRequest, AIResponse, TokenUsage
from app.integrations.ai.manager import AIModelManager, get_model_manager
from app.integrations.ai.model_registry import ModelCapabilityProfile, model_capability_registry
from app.nlp.quality import ResponseQualityEvaluator


@dataclass(slots=True)
class CandidateSolution:
    """Single model's independent candidate answer."""

    provider: str
    model: str
    content: str
    usage: TokenUsage
    latency_ms: float


@dataclass(slots=True)
class CollaborativeResult:
    """Synthesized result from multi-model collaborative reasoning."""

    content: str
    models_consulted: list[str]
    primary_provider: str
    primary_model: str
    disagreements_noted: bool
    usage: TokenUsage
    latency_ms: float
    candidates: list[CandidateSolution] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "models_consulted": self.models_consulted,
            "disagreements_noted": self.disagreements_noted,
            "candidate_count": len(self.candidates),
            "latency_ms": round(self.latency_ms, 2),
        }


class CollaborativeReasoningService:
    """Consults up to 2 compatible models on hard tasks, compares outputs, and synthesizes one answer."""

    MAX_CANDIDATES = 2

    def __init__(self, model_manager: AIModelManager | None = None) -> None:
        self._model_manager = model_manager

    @property
    def model_manager(self) -> AIModelManager:
        return self._model_manager or get_model_manager()

    def select_collaborative_models(
        self,
        *,
        required_capabilities: list[str],
        min_context_tokens: int = 1000,
    ) -> list[ModelCapabilityProfile]:
        """Select up to 2 distinct configured, approved, compatible models (preferring cross-provider diversity)."""
        mgr = self.model_manager
        cfg = mgr.config_service.get_runtime_config()
        chosen: list[ModelCapabilityProfile] = []
        seen_providers: set[str] = set()

        for slug in cfg.approved_providers:
            prov = mgr.registry.get(slug)
            if prov is None or not prov.is_configured:
                continue
            # Prefer configured/recommended model for that provider that satisfies capabilities
            candidates = [
                p
                for p in model_capability_registry.list_profiles(provider=slug)
                if p.available
                and not p.deprecated
                and all(p.supports_capability(c) for c in required_capabilities)
                and (p.context_window is None or min_context_tokens <= p.context_window)
            ]
            if not candidates:
                continue
            tier_rank = {"high": 0, "standard": 1, "fast": 2}
            active_model = mgr.config_service.get_model_for_provider(slug)
            candidates.sort(
                key=lambda p: (
                    0 if active_model and p.model_id == active_model else 1,
                    tier_rank.get(p.quality_tier, 9),
                    p.model_id,
                )
            )
            if slug not in seen_providers:
                chosen.append(candidates[0])
                seen_providers.add(slug)
            if len(chosen) >= self.MAX_CANDIDATES:
                break
        return chosen

    async def solve_collaboratively(
        self,
        *,
        messages: list[AIMessage],
        system_instruction: str,
        required_capabilities: list[str],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        user_id: UUID | None = None,
        session: AsyncSession | None = None,
    ) -> CollaborativeResult:
        """Generate independent candidate solutions from up to 2 models and synthesize if needed."""
        started = perf_counter()
        profiles = self.select_collaborative_models(required_capabilities=required_capabilities)
        if not profiles:
            # Fallback to standard single-model manager routing
            req = AIRequest(
                messages=messages,
                system_instruction=system_instruction,
                temperature=temperature,
                max_tokens=max_tokens,
                required_capabilities=required_capabilities,
                allow_fallback=True,
            )
            single = await self.model_manager.generate(req, session=session, user_id=user_id)
            return CollaborativeResult(
                content=ResponseQualityEvaluator.sanitize_output(single.content),
                models_consulted=[f"{single.provider}/{single.model}"],
                primary_provider=single.provider,
                primary_model=single.model,
                disagreements_noted=False,
                usage=single.usage,
                latency_ms=round((perf_counter() - started) * 1000, 2),
            )

        async def _run_one(prof: ModelCapabilityProfile) -> AIResponse:
            req = AIRequest(
                messages=messages,
                provider=prof.provider,
                model=prof.model_id,
                system_instruction=system_instruction,
                temperature=temperature,
                max_tokens=min(max_tokens, 2048),
                allow_fallback=False,
            )
            return await asyncio.wait_for(
                self.model_manager.generate(req, session=session, user_id=user_id),
                timeout=30.0,
            )

        raw_outcomes = await asyncio.gather(*[_run_one(p) for p in profiles], return_exceptions=True)
        candidates: list[CandidateSolution] = []
        total_prompt = 0
        total_comp = 0

        for out in raw_outcomes:
            if isinstance(out, AIResponse) and out.content.strip():
                cleaned = ResponseQualityEvaluator.sanitize_output(out.content)
                candidates.append(
                    CandidateSolution(
                        provider=out.provider,
                        model=out.model,
                        content=cleaned,
                        usage=out.usage,
                        latency_ms=out.latency_ms,
                    )
                )
                total_prompt += out.usage.prompt_tokens
                total_comp += out.usage.completion_tokens

        if not candidates:
            # All direct candidate calls failed; try standard manager with fallback
            req = AIRequest(
                messages=messages,
                system_instruction=system_instruction,
                temperature=temperature,
                max_tokens=max_tokens,
                required_capabilities=required_capabilities,
                allow_fallback=True,
            )
            single = await self.model_manager.generate(req, session=session, user_id=user_id)
            return CollaborativeResult(
                content=ResponseQualityEvaluator.sanitize_output(single.content),
                models_consulted=[f"{single.provider}/{single.model}"],
                primary_provider=single.provider,
                primary_model=single.model,
                disagreements_noted=False,
                usage=single.usage,
                latency_ms=round((perf_counter() - started) * 1000, 2),
            )

        if len(candidates) == 1:
            c0 = candidates[0]
            return CollaborativeResult(
                content=c0.content,
                models_consulted=[f"{c0.provider}/{c0.model}"],
                primary_provider=c0.provider,
                primary_model=c0.model,
                disagreements_noted=False,
                usage=c0.usage,
                latency_ms=round((perf_counter() - started) * 1000, 2),
                candidates=candidates,
            )

        # Synthesize 2 independent candidate solutions into one verified, coherent final answer
        c1, c2 = candidates[0], candidates[1]
        user_question = messages[-1].content if messages else ""
        synth_prompt = (
            f"Original Question:\n{user_question}\n\n"
            f"Candidate A ({c1.provider}/{c1.model}):\n{c1.content[:3500]}\n\n"
            f"Candidate B ({c2.provider}/{c2.model}):\n{c2.content[:3500]}\n\n"
            "Compare both candidates, resolve any disagreements using sound reasoning and facts, "
            "and produce ONE clear, accurate, complete final answer. Do not mention 'Candidate A' or 'Candidate B' unless noting a genuine uncertainty."
        )
        synth_req = AIRequest(
            messages=[AIMessage(role="user", content=synth_prompt)],
            provider=c1.provider,
            model=c1.model,
            system_instruction="You are a senior technical synthesizer. Combine the strongest verified points into one clear final response.",
            temperature=0.1,
            max_tokens=max_tokens,
            allow_fallback=True,
        )
        try:
            synth_res = await self.model_manager.generate(synth_req, session=session, user_id=user_id)
            total_prompt += synth_res.usage.prompt_tokens
            total_comp += synth_res.usage.completion_tokens
            final_text = ResponseQualityEvaluator.sanitize_output(synth_res.content)
            disagreed = c1.content[:120].lower() != c2.content[:120].lower()
            return CollaborativeResult(
                content=final_text,
                models_consulted=[f"{c1.provider}/{c1.model}", f"{c2.provider}/{c2.model}"],
                primary_provider=synth_res.provider,
                primary_model=synth_res.model,
                disagreements_noted=disagreed,
                usage=TokenUsage(
                    prompt_tokens=total_prompt,
                    completion_tokens=total_comp,
                    total_tokens=total_prompt + total_comp,
                ),
                latency_ms=round((perf_counter() - started) * 1000, 2),
                candidates=candidates,
            )
        except Exception:
            return CollaborativeResult(
                content=c1.content,
                models_consulted=[f"{c1.provider}/{c1.model}", f"{c2.provider}/{c2.model}"],
                primary_provider=c1.provider,
                primary_model=c1.model,
                disagreements_noted=False,
                usage=TokenUsage(
                    prompt_tokens=total_prompt,
                    completion_tokens=total_comp,
                    total_tokens=total_prompt + total_comp,
                ),
                latency_ms=round((perf_counter() - started) * 1000, 2),
                candidates=candidates,
            )


collaborative_reasoning_service = CollaborativeReasoningService()
