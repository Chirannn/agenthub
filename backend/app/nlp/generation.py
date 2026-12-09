"""High-Quality Natural Language Response Generation & Streaming Service."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.ai.base import AIMessage, AIRequest, TokenUsage
from app.integrations.ai.manager import AIModelManager, get_model_manager
from app.nlp.context import ConversationContextPackage, ConversationContextService, conversation_context_service
from app.nlp.nlu import NLUAnalysis, NaturalLanguageUnderstandingService, nlu_service
from app.nlp.quality import QualityCheckResult, ResponseQualityEvaluator, response_quality_evaluator
from app.vision.multimodal import MultimodalProcessingService, multimodal_service

_DIRECT_ASSISTANT_SYSTEM_PROMPT = """You are AgentHub, an intelligent, accurate, context-aware AI assistant.

Core response principles:
1. Answer the user's actual request directly, clearly, and completely.
2. Use the conversation history to resolve follow-up references ('it', 'that', 'the second point', etc.).
3. Strictly obey explicit constraints, negations ('do not...', 'without...'), and requested output formats.
4. Be concise when asked to be brief, and thorough when asked for depth or step-by-step explanations.
5. Never repeat generic introductions, unnecessary disclaimers, or fabricated facts.
6. If something is uncertain or unknown, state it clearly rather than guessing.
7. Respond in the same language the user writes in unless asked otherwise."""


@dataclass(slots=True)
class ChatGenerationResult:
    """Result of a context-aware, capability-routed chat or multimodal request."""

    content: str
    execution_mode: str  # direct | multimodal | multi_agent
    nlu: NLUAnalysis
    quality: QualityCheckResult
    provider: str | None = None
    model: str | None = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    fallback_used: bool = False
    image_ids: list[str] = field(default_factory=list)
    processed_outputs: list[dict[str, Any]] = field(default_factory=list)
    ocr_results: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "content": self.content,
            "execution_mode": self.execution_mode,
            "nlu": self.nlu.to_dict(),
            "quality": self.quality.to_dict(),
            "provider": self.provider,
            "model": self.model,
            "usage": {
                "prompt_tokens": self.usage.prompt_tokens,
                "completion_tokens": self.usage.completion_tokens,
                "total_tokens": self.usage.total_tokens,
            },
            "latency_ms": self.latency_ms,
            "fallback_used": self.fallback_used,
            "image_ids": self.image_ids,
            "processed_outputs": self.processed_outputs,
            "ocr_results": self.ocr_results,
            "notes": self.notes,
        }


class ResponseGenerationService:
    """Orchestrates NLU, conversation context, capability-aware model routing, and quality checks."""

    def __init__(
        self,
        *,
        model_manager: AIModelManager | None = None,
        nlu: NaturalLanguageUnderstandingService | None = None,
        context_svc: ConversationContextService | None = None,
        multimodal: MultimodalProcessingService | None = None,
        quality_eval: ResponseQualityEvaluator | None = None,
    ) -> None:
        self._model_manager = model_manager
        self.nlu = nlu or nlu_service
        self.context_svc = context_svc or conversation_context_service
        self.multimodal = multimodal or multimodal_service
        self.quality_eval = quality_eval or response_quality_evaluator

    @property
    def model_manager(self) -> AIModelManager:
        return self._model_manager or get_model_manager()

    @staticmethod
    def _build_system_instruction(
        nlu: NLUAnalysis,
        ctx: ConversationContextPackage,
    ) -> str:
        parts = [_DIRECT_ASSISTANT_SYSTEM_PROMPT]
        if ctx.conversation_summary:
            parts.append(f"Conversation Summary:\n{ctx.conversation_summary}")
        if ctx.memory_snippets and not ctx.topic_shifted:
            parts.append("Relevant User/Project Context:\n- " + "\n- ".join(ctx.memory_snippets))
        if nlu.constraints:
            parts.append("Explicit Constraints:\n- " + "\n- ".join(nlu.constraints))
        if nlu.negations:
            parts.append("Restrictions (DO NOT violate):\n- " + "\n- ".join(nlu.negations))
        if nlu.conditionals:
            parts.append("Conditional Instructions:\n- " + "\n- ".join(nlu.conditionals))
        return "\n\n".join(parts)

    async def generate_response(
        self,
        *,
        prompt: str,
        user_id: str,
        conversation_id: str | None = None,
        image_ids: list[str] | None = None,
        document_text: str | None = None,
        project_key: str | None = None,
        allow_memory_read: bool = True,
        provider: str | None = None,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        session: AsyncSession | None = None,
    ) -> ChatGenerationResult:
        """Generate a context-aware, capability-routed response for text or multimodal input."""
        ctx = await self.context_svc.build_context(
            user_id=user_id,
            current_prompt=prompt,
            conversation_id=conversation_id,
            explicit_image_ids=image_ids,
            project_key=project_key,
            allow_memory_read=allow_memory_read,
            session=session,
        )

        # Only treat as multimodal if explicit images were attached OR the user is asking about conversation images
        effective_images = list(image_ids or [])
        if not effective_images and ctx.active_image_ids:
            # Keep image context for visual follow-ups unless topic clearly shifted to something unrelated
            if not ctx.topic_shifted:
                effective_images = list(ctx.active_image_ids)

        # Use fast structural NLU for short/direct messages to avoid double LLM latency;
        # use LLM-backed NLU only for longer or multi-clause requests.
        should_use_llm_nlu = not effective_images and (
            len(prompt.split()) > 12 or ("\n" in prompt) or (";" in prompt)
        )
        nlu = await self.nlu.analyze(
            prompt,
            history=ctx.history_messages,
            has_images=bool(effective_images),
            use_llm=should_use_llm_nlu,
        )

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
            cleaned = self.quality_eval.sanitize_output(mm_res.content)
            quality = self.quality_eval.evaluate(
                user_prompt=prompt,
                response_text=cleaned,
                constraints=nlu.constraints,
                negations=nlu.negations,
            )
            return ChatGenerationResult(
                content=cleaned,
                execution_mode="multimodal",
                nlu=nlu,
                quality=quality,
                provider=mm_res.provider,
                model=mm_res.model,
                usage=mm_res.usage,
                latency_ms=mm_res.latency_ms,
                fallback_used=mm_res.fallback_used,
                image_ids=mm_res.image_ids,
                processed_outputs=mm_res.processed_outputs,
                ocr_results=mm_res.ocr_results,
                notes=mm_res.notes,
            )

        # Direct NLP generation with full conversation history & constraints
        sys_inst = self._build_system_instruction(nlu, ctx)
        messages = list(ctx.history_messages)
        effective_prompt = prompt
        if document_text:
            effective_prompt = f"Document Context:\n{document_text[:12000]}\n\nUser Request:\n{prompt}"
        messages.append(AIMessage(role="user", content=effective_prompt))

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
            temperature=temperature,
            max_tokens=max_tokens,
            required_capabilities=nlu.required_capabilities,
            task_category=nlu.task_category,
            allow_fallback=True,
        )
        ai_res = await self.model_manager.generate(req, session=session, user_id=user_uuid)
        cleaned = self.quality_eval.sanitize_output(ai_res.content)
        quality = self.quality_eval.evaluate(
            user_prompt=prompt,
            response_text=cleaned,
            constraints=nlu.constraints,
            negations=nlu.negations,
        )
        return ChatGenerationResult(
            content=cleaned,
            execution_mode="direct",
            nlu=nlu,
            quality=quality,
            provider=ai_res.provider,
            model=ai_res.model,
            usage=ai_res.usage,
            latency_ms=ai_res.latency_ms,
            fallback_used=ai_res.fallback_used,
        )

    async def stream_response(
        self,
        *,
        prompt: str,
        user_id: str,
        conversation_id: str | None = None,
        image_ids: list[str] | None = None,
        project_key: str | None = None,
        allow_memory_read: bool = True,
        provider: str | None = None,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        session: AsyncSession | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream a context-aware chat response as normalized SSE dicts."""
        ctx = await self.context_svc.build_context(
            user_id=user_id,
            current_prompt=prompt,
            conversation_id=conversation_id,
            explicit_image_ids=image_ids,
            project_key=project_key,
            allow_memory_read=allow_memory_read,
            session=session,
        )
        effective_images = list(image_ids or [])
        if not effective_images and ctx.active_image_ids and not ctx.topic_shifted:
            effective_images = list(ctx.active_image_ids)

        if effective_images:
            yield {"event": "status", "phase": "analyzing_image"}
            res = await self.generate_response(
                prompt=prompt,
                user_id=user_id,
                conversation_id=conversation_id,
                image_ids=effective_images,
                project_key=project_key,
                allow_memory_read=allow_memory_read,
                provider=provider,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                session=session,
            )
            yield {"event": "delta", "delta": res.content, "provider": res.provider, "model": res.model}
            yield {"event": "done", **res.to_dict()}
            return

        nlu = self.nlu.heuristic_analyze(prompt, history=ctx.history_messages, has_images=False)
        sys_inst = self._build_system_instruction(nlu, ctx)
        messages = list(ctx.history_messages) + [AIMessage(role="user", content=prompt)]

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
            temperature=temperature,
            max_tokens=max_tokens,
            required_capabilities=nlu.required_capabilities,
            task_category=nlu.task_category,
            allow_fallback=True,
        )
        async for evt in self.model_manager.stream(req, session=session, user_id=user_uuid):
            yield {
                "event": evt.event,
                "provider": evt.provider,
                "model": evt.model,
                "delta": evt.delta,
                "content": evt.content,
                "latency_ms": evt.latency_ms,
                "fallback_used": evt.fallback_used,
                "error": evt.error,
                "usage": {
                    "prompt_tokens": evt.usage.prompt_tokens,
                    "completion_tokens": evt.usage.completion_tokens,
                    "total_tokens": evt.usage.total_tokens,
                }
                if evt.usage
                else None,
            }


response_generation_service = ResponseGenerationService()
