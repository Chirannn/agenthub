"""Centralized Universal Reasoning Engine (URE) for AgentHub Phase 13."""

from dataclasses import dataclass, field
import re
from time import perf_counter
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext, AgentPermissions
from app.integrations.ai.base import AIMessage, AIRequest, TokenUsage
from app.integrations.ai.manager import AIModelManager, get_model_manager
from app.nlp.context import ConversationContextPackage, ConversationContextService, conversation_context_service
from app.nlp.nlu import NLUAnalysis, NaturalLanguageUnderstandingService, nlu_service
from app.nlp.quality import ResponseQualityEvaluator
from app.reasoning.answer_verifier import AnswerQualityVerifier, AnswerVerificationReport, answer_verifier
from app.reasoning.collaborative import collaborative_reasoning_service
from app.reasoning.computation import ComputationEngine, ComputationResult, computation_engine
from app.vision.multimodal import MultimodalProcessingService, multimodal_service

ReasoningMode = Literal["fast", "balanced", "deep"]
ReasoningStrategy = Literal[
    "direct",
    "multi_step",
    "mathematical",
    "logical",
    "scientific",
    "programming",
    "research",
    "multimodal",
]

_STRATEGY_PROMPTS: dict[ReasoningStrategy, str] = {
    "direct": (
        "Provide a clear, accurate, direct answer. Avoid unnecessary filler or repeated introductions."
    ),
    "multi_step": (
        "Break the problem into clear, ordered steps, address every constraint and sub-question, and synthesize a complete conclusion."
    ),
    "mathematical": (
        "Solve the mathematical problem rigorously. Show key steps cleanly, state any assumptions, "
        "and ensure your final result matches the verified deterministic calculation when provided."
    ),
    "logical": (
        "Analyze premises, conditions, and constraints systematically. Check for contradictions and state the logical conclusion clearly."
    ),
    "scientific": (
        "Provide an evidence-based scientific explanation. Clearly distinguish established scientific facts "
        "from hypotheses, estimates, or active uncertainties, and maintain unit consistency."
    ),
    "programming": (
        "Provide accurate, production-grade programming and engineering reasoning. Identify root causes, "
        "explain edge cases, and provide clean, working code or architectural guidance."
    ),
    "research": (
        "Synthesize findings from the retrieved sources accurately. Cite source URLs/titles where provided, "
        "distinguish sourced facts from interpretation, and never fabricate citations."
    ),
    "multimodal": (
        "Reason directly from the attached visual/document content. State uncertainty clearly if details are not visible."
    ),
}


@dataclass(slots=True)
class UniversalReasoningResult:
    """Complete output of the Universal Reasoning Engine."""

    content: str
    reasoning_mode: ReasoningMode
    strategy: ReasoningStrategy
    execution_mode: str  # direct | multimodal | multi_agent
    nlu: NLUAnalysis
    verification: AnswerVerificationReport
    provider: str | None = None
    model: str | None = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    fallback_used: bool = False
    tools_used: list[str] = field(default_factory=list)
    calculations: dict[str, Any] | None = None
    provenance: list[dict[str, Any]] = field(default_factory=list)
    image_ids: list[str] = field(default_factory=list)
    processed_outputs: list[dict[str, Any]] = field(default_factory=list)
    ocr_results: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "content": self.content,
            "reasoning_mode": self.reasoning_mode,
            "strategy": self.strategy,
            "execution_mode": self.execution_mode,
            "nlu": self.nlu.to_dict(),
            "quality": self.verification.to_dict(),
            "verification": self.verification.to_dict(),
            "provider": self.provider,
            "model": self.model,
            "usage": {
                "prompt_tokens": self.usage.prompt_tokens,
                "completion_tokens": self.usage.completion_tokens,
                "total_tokens": self.usage.total_tokens,
            },
            "latency_ms": self.latency_ms,
            "fallback_used": self.fallback_used,
            "tools_used": self.tools_used,
            "calculations": self.calculations,
            "provenance": self.provenance,
            "image_ids": self.image_ids,
            "processed_outputs": self.processed_outputs,
            "ocr_results": self.ocr_results,
            "notes": self.notes,
        }


class UniversalReasoningEngine:
    """Central intelligence layer orchestrating NLU, strategy, tools, computation, routing, and verification."""

    def __init__(
        self,
        *,
        model_manager: AIModelManager | None = None,
        nlu: NaturalLanguageUnderstandingService | None = None,
        context_svc: ConversationContextService | None = None,
        computation: ComputationEngine | None = None,
        verifier: AnswerQualityVerifier | None = None,
        multimodal: MultimodalProcessingService | None = None,
    ) -> None:
        self._model_manager = model_manager
        self.nlu = nlu or nlu_service
        self.context_svc = context_svc or conversation_context_service
        self.computation = computation or computation_engine
        self.verifier = verifier or answer_verifier
        self.multimodal = multimodal or multimodal_service

    @property
    def model_manager(self) -> AIModelManager:
        return self._model_manager or get_model_manager()

    @staticmethod
    def select_strategy(
        prompt: str,
        *,
        nlu: NLUAnalysis,
        has_images: bool = False,
        computation: ComputationResult | None = None,
    ) -> ReasoningStrategy:
        """Select the optimal reasoning strategy from NLU, modality, and problem structure."""
        if has_images:
            return "multimodal"
        if computation and computation.handled:
            return "mathematical"

        lower = prompt.lower()
        if any(
            tok in lower
            for tok in (
                "equation",
                "derivative",
                "integral",
                "matrix",
                "probability",
                "variance",
                "standard deviation",
                "trigonometry",
                "quadratic",
                "solve for",
                "calculate",
            )
        ):
            return "mathematical"
        if len(nlu.sub_instructions) >= 2 or len(AnswerQualityVerifier.split_sub_questions(prompt)) >= 3:
            return "multi_step"
        if nlu.intent == "coding" or any(
            tok in lower
            for tok in (
                "python",
                "typescript",
                "javascript",
                "sql",
                "bug",
                "debug",
                "stack trace",
                "algorithm",
                "system design",
                "database",
                "refactor",
                "function",
                "api ",
            )
        ):
            return "programming"
        if any(
            tok in lower
            for tok in (
                "hypothesis",
                "experiment",
                "physics",
                "chemistry",
                "biology",
                "greenhouse",
                "thermodynamics",
                "quantum",
                "photosynthesis",
                "scientific",
                "units",
            )
        ):
            return "scientific"
        if any(
            tok in lower
            for tok in (
                "latest",
                "current",
                "recent",
                "2025",
                "2026",
                "news",
                "research",
                "sources",
                "citations",
                "developments in",
            )
        ):
            return "research"
        if len(nlu.sub_instructions) >= 2 or len(AnswerQualityVerifier.split_sub_questions(prompt)) >= 2:
            return "multi_step"
        if any(
            tok in lower
            for tok in (
                "if ",
                "implies",
                "contradiction",
                "deduce",
                "logical",
                "none of",
                "constraint",
                "compare",
                "trade-off",
                "tradeoff",
            )
        ):
            return "logical"
        return "direct"

    @staticmethod
    def _capabilities_for_mode(mode: ReasoningMode, strategy: ReasoningStrategy) -> list[str]:
        if strategy == "multimodal":
            return ["vision"]
        if mode == "fast":
            return ["fast"]
        if strategy == "programming":
            return ["coding", "reasoning"] if mode == "deep" else ["coding"]
        if strategy in ("mathematical", "logical", "scientific", "multi_step", "research") or mode == "deep":
            return ["reasoning"]
        return ["text"]

    @staticmethod
    def _build_system_instruction(
        *,
        mode: ReasoningMode,
        strategy: ReasoningStrategy,
        nlu: NLUAnalysis,
        ctx: ConversationContextPackage,
        response_style: str | None = None,
        computation: ComputationResult | None = None,
        search_results: list[dict[str, Any]] | None = None,
    ) -> str:
        parts = [
            "You are AgentHub's Universal Reasoning Engine — an accurate, context-aware, honest AI assistant.",
            f"Reasoning Mode: {mode.upper()} | Strategy: {strategy.upper()}",
            _STRATEGY_PROMPTS[strategy],
            "Strict honesty & clarity rules:\n"
            "- Never expose private chain-of-thought or <think> tags.\n"
            "- Never fabricate sources, calculations, or tool results.\n"
            "- State assumptions and uncertainty clearly when information is incomplete.",
        ]
        if response_style:
            parts.append(f"Requested Response Style: {response_style}")
        if ctx.conversation_summary:
            parts.append(f"Conversation Summary:\n{ctx.conversation_summary}")
        if ctx.memory_snippets and not ctx.topic_shifted:
            parts.append("Relevant Authorized Context:\n- " + "\n- ".join(ctx.memory_snippets))
        if nlu.constraints:
            parts.append("Explicit Constraints:\n- " + "\n- ".join(nlu.constraints))
        if nlu.negations:
            parts.append("Restrictions (DO NOT violate):\n- " + "\n- ".join(nlu.negations))
        if computation and computation.handled:
            parts.append(
                f"Verified Deterministic Computation ({computation.operation}):\n"
                f"Expression: {computation.input_expression}\n"
                f"Result: {computation.result_text}\n"
                f"Verification: {computation.verification_note}"
            )
        if search_results:
            formatted = "\n".join(
                f"- {r.get('title', 'Source')} ({r.get('url', '')}): {r.get('snippet', '')}"
                for r in search_results[:5]
            )
            parts.append(f"Retrieved Authorized Web Sources:\n{formatted}")
        return "\n\n".join(parts)

    async def solve(
        self,
        *,
        prompt: str,
        user_id: str,
        reasoning_mode: ReasoningMode = "balanced",
        conversation_id: str | None = None,
        image_ids: list[str] | None = None,
        document_text: str | None = None,
        project_key: str | None = None,
        response_style: str | None = None,
        allow_memory_read: bool = True,
        allow_web_search: bool = False,
        allow_code_exec: bool = False,
        provider: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        session: AsyncSession | None = None,
    ) -> UniversalReasoningResult:
        """Execute the full Universal Reasoning Engine pipeline."""
        started = perf_counter()
        tools_used: list[str] = []
        provenance: list[dict[str, Any]] = [{"source_type": "user_provided", "detail": "User prompt"}]

        # 1. Context & Memory Retrieval
        ctx = await self.context_svc.build_context(
            user_id=user_id,
            current_prompt=prompt,
            conversation_id=conversation_id,
            explicit_image_ids=image_ids,
            project_key=project_key,
            allow_memory_read=allow_memory_read,
            session=session,
        )
        if ctx.memory_snippets:
            provenance.append({"source_type": "authorized_memory", "count": len(ctx.memory_snippets)})
        if document_text:
            provenance.append({"source_type": "user_provided_document", "chars": len(document_text)})

        effective_images = list(image_ids or [])
        if not effective_images and ctx.active_image_ids and not ctx.topic_shifted:
            effective_images = list(ctx.active_image_ids)

        # 2. Input Understanding (NLU)
        use_llm_nlu = (
            reasoning_mode in ("balanced", "deep")
            and not effective_images
            and (len(prompt.split()) > 12 or "\n" in prompt or ";" in prompt)
        )
        nlu = await self.nlu.analyze(
            prompt,
            history=ctx.history_messages,
            has_images=bool(effective_images),
            use_llm=use_llm_nlu,
        )

        # 3. Deterministic Math Computation (if applicable)
        comp_res: ComputationResult | None = None
        if not effective_images:
            comp_res = self.computation.solve_equation_or_expression(prompt)
            if comp_res and comp_res.handled:
                tools_used.append("sympy_computation")
                provenance.append(
                    {
                        "source_type": "calculated_result",
                        "operation": comp_res.operation,
                        "verified": comp_res.verified,
                    }
                )

        # 4. Reasoning Strategy Selection
        strategy = self.select_strategy(
            prompt,
            nlu=nlu,
            has_images=bool(effective_images),
            computation=comp_res,
        )

        # 5. Multimodal fast-path via Phase 12
        if effective_images:
            mm_res = await self.multimodal.process_request(
                prompt=prompt,
                user_id=user_id,
                image_ids=effective_images,
                document_text=document_text,
                history=ctx.history_messages,
                provider=provider,
                model=model,
                session=session,
            )
            cleaned = ResponseQualityEvaluator.sanitize_output(mm_res.content)
            ver = self.verifier.verify(
                user_prompt=prompt,
                answer_text=cleaned,
                constraints=nlu.constraints,
                negations=nlu.negations,
                provenance_items=provenance,
            )
            return UniversalReasoningResult(
                content=cleaned,
                reasoning_mode=reasoning_mode,
                strategy="multimodal",
                execution_mode="multimodal",
                nlu=nlu,
                verification=ver,
                provider=mm_res.provider,
                model=mm_res.model,
                usage=mm_res.usage,
                latency_ms=round((perf_counter() - started) * 1000, 2),
                fallback_used=mm_res.fallback_used,
                tools_used=tools_used + (["rapidocr"] if mm_res.ocr_results else []),
                provenance=provenance,
                image_ids=mm_res.image_ids,
                processed_outputs=mm_res.processed_outputs,
                ocr_results=mm_res.ocr_results,
                notes=mm_res.notes,
            )

        # 6. Optional Authorized Web Search for Research Strategy (in balanced/deep when permitted)
        search_results: list[dict[str, Any]] = []
        if strategy == "research" and allow_web_search and reasoning_mode in ("balanced", "deep"):
            try:
                from app.tools.manager import tool_manager

                tool_ctx = AgentExecutionContext(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    permissions=AgentPermissions(
                        allow_web_search=True,
                        approved_tools=["web_search"],
                    ),
                )
                search_out = await tool_manager.execute(
                    "web_search",
                    {"query": prompt[:300], "max_results": 4},
                    context=tool_ctx,
                )
                if isinstance(search_out.output, dict) and search_out.output.get("results"):
                    search_results = list(search_out.output["results"])
                    tools_used.append("web_search")
                    provenance.append({"source_type": "retrieved_search", "count": len(search_results)})
            except Exception:
                pass

        # 7. Optional Safe AST Analysis for Python snippets in programming strategy
        if strategy == "programming" and "def " in prompt and reasoning_mode in ("balanced", "deep"):
            code_match = re.search(r"```(?:python)?\s*([\s\S]*?)```", prompt)
            snippet = code_match.group(1) if code_match else None
            if snippet:
                try:
                    from app.tools.manager import tool_manager

                    tool_ctx = AgentExecutionContext(user_id=user_id, conversation_id=conversation_id)
                    await tool_manager.execute("code_analyze", {"code": snippet}, context=tool_ctx)
                    tools_used.append("code_analyze")
                except Exception:
                    pass

        # 8. Model Capability Selection & Reasoning Execution
        req_caps = self._capabilities_for_mode(reasoning_mode, strategy)
        eff_temp = temperature if temperature is not None else (0.2 if reasoning_mode == "deep" else 0.3)
        eff_max_tokens = max_tokens if max_tokens is not None else (4096 if reasoning_mode == "deep" else (1024 if reasoning_mode == "fast" else 2048))

        sys_inst = self._build_system_instruction(
            mode=reasoning_mode,
            strategy=strategy,
            nlu=nlu,
            ctx=ctx,
            response_style=response_style,
            computation=comp_res,
            search_results=search_results,
        )

        effective_prompt = prompt
        if document_text:
            effective_prompt = f"Document Content:\n{document_text[:16000]}\n\nUser Request:\n{prompt}"

        messages = list(ctx.history_messages) + [AIMessage(role="user", content=effective_prompt)]

        user_uuid: UUID | None = None
        try:
            user_uuid = UUID(str(user_id))
        except ValueError:
            user_uuid = None

        req = AIRequest(
            messages=messages,
            provider=provider,
            model=model,
            system_instruction=sys_inst,
            temperature=eff_temp,
            max_tokens=eff_max_tokens,
            required_capabilities=req_caps,
            task_category=strategy,
            allow_fallback=True,
        )
        # In DEEP mode on hard strategies (when no explicit model override is forced),
        # use bounded Multi-Model Collaborative Reasoning if 2+ compatible providers are configured.
        collab_meta: dict[str, Any] | None = None
        if (
            reasoning_mode == "deep"
            and not provider
            and not model
            and strategy in ("mathematical", "logical", "scientific", "programming", "multi_step", "research")
            and len(collaborative_reasoning_service.select_collaborative_models(required_capabilities=req_caps)) >= 2
        ):
            collab_res = await collaborative_reasoning_service.solve_collaboratively(
                messages=messages,
                system_instruction=sys_inst,
                required_capabilities=req_caps,
                temperature=eff_temp,
                max_tokens=eff_max_tokens,
                user_id=user_uuid,
                session=session,
            )
            cleaned = collab_res.content
            used_provider = collab_res.primary_provider
            used_model = collab_res.primary_model
            used_usage = collab_res.usage
            used_fallback = False
            collab_meta = collab_res.to_dict()
            provenance.append({"source_type": "collaborative_models", "models": collab_res.models_consulted})
        else:
            ai_res = await self.model_manager.generate(req, session=session, user_id=user_uuid)
            provenance.append({"source_type": "model_knowledge", "provider": ai_res.provider, "model": ai_res.model})
            cleaned = ResponseQualityEvaluator.sanitize_output(ai_res.content)
            used_provider = ai_res.provider
            used_model = ai_res.model
            used_usage = ai_res.usage
            used_fallback = ai_res.fallback_used

        # 9. Answer Quality & Independent Verification
        ver = self.verifier.verify(
            user_prompt=prompt,
            answer_text=cleaned,
            strategy=strategy,
            constraints=nlu.constraints,
            negations=nlu.negations,
            computation=comp_res,
            provenance_items=provenance,
            search_results=search_results if strategy == "research" else None,
        )

        # Bounded 1-shot refinement in Deep mode if verification flagged math mismatch or missing sub-questions
        if reasoning_mode == "deep" and (ver.math_verified is False or ver.missing_sub_questions):
            repair_note = " ".join(ver.warnings)
            repair_prompt = (
                f"Review and refine your previous answer to address these verification issues:\n{repair_note}\n\n"
                f"Original Question:\n{effective_prompt}\n\nPrevious Draft:\n{cleaned}"
            )
            repair_req = AIRequest(
                messages=[AIMessage(role="user", content=repair_prompt)],
                provider=used_provider,
                model=used_model,
                system_instruction=sys_inst,
                temperature=0.1,
                max_tokens=eff_max_tokens,
                allow_fallback=True,
            )
            try:
                repair_res = await self.model_manager.generate(repair_req, session=session, user_id=user_uuid)
                cleaned = ResponseQualityEvaluator.sanitize_output(repair_res.content)
                ver = self.verifier.verify(
                    user_prompt=prompt,
                    answer_text=cleaned,
                    strategy=strategy,
                    constraints=nlu.constraints,
                    negations=nlu.negations,
                    computation=comp_res,
                    provenance_items=provenance,
                    search_results=search_results if strategy == "research" else None,
                )
            except Exception:
                pass

        notes_list: list[str] = []
        if collab_meta:
            notes_list.append(f"Collaborative reasoning consulted: {', '.join(collab_meta['models_consulted'])}")

        return UniversalReasoningResult(
            content=cleaned,
            reasoning_mode=reasoning_mode,
            strategy=strategy,
            execution_mode="direct",
            nlu=nlu,
            verification=ver,
            provider=used_provider,
            model=used_model,
            usage=used_usage,
            latency_ms=round((perf_counter() - started) * 1000, 2),
            fallback_used=used_fallback,
            tools_used=tools_used,
            calculations=comp_res.to_dict() if comp_res else None,
            provenance=provenance,
            notes=notes_list,
        )


universal_reasoning_engine = UniversalReasoningEngine()
