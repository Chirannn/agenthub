"""Natural Language Understanding (NLU) Service using LLM reasoning + structural guards."""

from dataclasses import dataclass, field
import json
import re
from typing import Any

from app.integrations.ai.base import AIMessage, AIRequest
from app.integrations.ai.manager import AIModelManager, get_model_manager

_NLU_SYSTEM_PROMPT = """You are AgentHub's Natural Language Understanding (NLU) analyzer.
Analyze the user's message in the context of the conversation history and return ONLY a valid JSON object with:
{
  "intent": "question|explanation|summarization|coding|analysis|comparison|creative|follow_up|correction|clarification|image_understanding|image_processing|ocr|multi_agent_workflow|general_chat",
  "execution_mode": "direct|multimodal|multi_agent",
  "task_category": "text|reasoning|coding|vision|ocr|fast|multimodal",
  "resolved_request": "self-contained restatement resolving pronouns like 'it', 'that', 'the second point' using history",
  "entities": ["key entities or topics"],
  "constraints": ["explicit positive constraints"],
  "negations": ["explicit things NOT to do, e.g. 'do not change the design'"],
  "conditionals": ["if/unless conditions"],
  "sub_instructions": ["distinct parts if the user asked multiple things"],
  "is_follow_up": true/false,
  "requires_clarification": true/false,
  "clarification_question": "only if genuinely impossible to proceed without more info, else null",
  "required_capabilities": ["text|reasoning|coding|vision|ocr|fast"]
}
Rules:
- If the message is a follow-up (e.g. 'make it shorter', 'compare it with X', 'explain the second point') and conversation history exists, resolve the reference and set requires_clarification=false.
- Use execution_mode='direct' for normal questions, explanations, summaries, coding help, comparisons, and follow-ups.
- Use execution_mode='multimodal' if images are attached or image/OCR operations are requested.
- Use execution_mode='multi_agent' ONLY for complex multi-step workflows, repository/tool execution, or explicit multi-agent research/project tasks."""


@dataclass(slots=True)
class NLUAnalysis:
    """Structured NLU understanding of a user message."""

    raw_prompt: str
    intent: str = "general_chat"
    execution_mode: str = "direct"  # direct | multimodal | multi_agent
    task_category: str = "text"
    resolved_request: str = ""
    entities: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    negations: list[str] = field(default_factory=list)
    conditionals: list[str] = field(default_factory=list)
    sub_instructions: list[str] = field(default_factory=list)
    is_follow_up: bool = False
    requires_clarification: bool = False
    clarification_question: str | None = None
    required_capabilities: list[str] = field(default_factory=lambda: ["text"])
    used_llm: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw_prompt": self.raw_prompt,
            "intent": self.intent,
            "execution_mode": self.execution_mode,
            "task_category": self.task_category,
            "resolved_request": self.resolved_request or self.raw_prompt,
            "entities": self.entities,
            "constraints": self.constraints,
            "negations": self.negations,
            "conditionals": self.conditionals,
            "sub_instructions": self.sub_instructions,
            "is_follow_up": self.is_follow_up,
            "requires_clarification": self.requires_clarification,
            "clarification_question": self.clarification_question,
            "required_capabilities": self.required_capabilities,
            "used_llm": self.used_llm,
        }


class NaturalLanguageUnderstandingService:
    """Understands user intent, references, constraints, negation, and execution routing."""

    def __init__(self, model_manager: AIModelManager | None = None) -> None:
        self._model_manager = model_manager

    @property
    def model_manager(self) -> AIModelManager:
        return self._model_manager or get_model_manager()

    @staticmethod
    def _extract_negations(text: str) -> list[str]:
        patterns = re.findall(
            r"(?:don't|do not|never|avoid|without)\s+[^.!?\n,;]+",
            text,
            flags=re.IGNORECASE,
        )
        return [p.strip() for p in patterns[:5]]

    @staticmethod
    def _extract_conditionals(text: str) -> list[str]:
        patterns = re.findall(
            r"(?:if|unless|when|provided that)\s+[^.!?\n]+",
            text,
            flags=re.IGNORECASE,
        )
        return [p.strip() for p in patterns[:5]]

    def heuristic_analyze(
        self,
        prompt: str,
        *,
        history: list[AIMessage] | None = None,
        has_images: bool = False,
    ) -> NLUAnalysis:
        """Fast structural NLU fallback used when no LLM is configured or for pre-routing."""
        cleaned = " ".join(prompt.strip().split())
        lower = cleaned.lower()
        hist = history or []
        negations = self._extract_negations(cleaned)
        conditionals = self._extract_conditionals(cleaned)

        is_follow_up = bool(hist) and any(
            re.search(rf"\b{tok}\b", lower)
            for tok in ("it", "that", "this", "they", "them", "shorter", "longer", "simpler", "second", "first", "previous", "above", "again", "more")
        )

        if has_images:
            mode = "multimodal"
            caps = ["vision"]
            if any(k in lower for k in ("extract text", "ocr", "written", "read text")):
                intent = "ocr"
                caps = ["ocr"]
            elif any(k in lower for k in ("resize", "crop", "rotate", "flip", "compress", "convert", "grayscale", "enhance")):
                intent = "image_processing"
                caps = ["image_processing"]
            else:
                intent = "image_understanding"
            task_cat = "vision"
        else:
            caps = ["text"]
            intent = "general_chat"
            task_cat = "text"
            mode = "direct"

            if any(k in lower for k in ("code", "python", "typescript", "function", "bug", "debug", "refactor", "sql", "api")):
                intent = "coding"
                task_cat = "coding"
                caps = ["coding"]
            elif any(k in lower for k in ("summarize", "summary", "tldr", "shorter")):
                intent = "summarization"
            elif any(k in lower for k in ("compare", "difference", "versus", "vs", "analyze", "architecture", "tradeoff")):
                intent = "comparison" if "compare" in lower or "vs" in lower else "analysis"
                task_cat = "reasoning"
                caps = ["reasoning"]
            elif any(k in lower for k in ("multi-agent", "workflow", "execute tool", "run in sandbox", "research report")):
                intent = "multi_agent_workflow"
                mode = "multi_agent"
                task_cat = "reasoning"
                caps = ["reasoning"]

        # Only require clarification if prompt is genuinely empty/unintelligible AND no history exists
        requires_clarification = len(cleaned) < 2 and not hist
        return NLUAnalysis(
            raw_prompt=prompt,
            intent=intent,
            execution_mode=mode,
            task_category=task_cat,
            resolved_request=cleaned,
            negations=negations,
            conditionals=conditionals,
            is_follow_up=is_follow_up,
            requires_clarification=requires_clarification,
            clarification_question="Could you share what you would like help with?" if requires_clarification else None,
            required_capabilities=caps,
            used_llm=False,
        )

    async def analyze(
        self,
        prompt: str,
        *,
        history: list[AIMessage] | None = None,
        has_images: bool = False,
        use_llm: bool = True,
    ) -> NLUAnalysis:
        """Analyze user request using LLM NLU when configured, with deterministic fallback."""
        base = self.heuristic_analyze(prompt, history=history, has_images=has_images)
        if not use_llm or has_images:
            # For multimodal, heuristic already routes directly to multimodal pipeline
            return base

        # Check if any text provider is configured before attempting LLM NLU
        providers = self.model_manager.registry.list_providers()
        if not any(p.is_configured for p in providers):
            return base

        try:
            hist_preview = ""
            if history:
                recent = history[-6:]
                hist_preview = "\n".join(f"{m.role}: {m.content[:300]}" for m in recent)
            user_msg = f"Conversation History:\n{hist_preview or '(none)'}\n\nCurrent User Message:\n{prompt}"
            req = AIRequest(
                messages=[AIMessage(role="user", content=user_msg)],
                system_instruction=_NLU_SYSTEM_PROMPT,
                temperature=0.0,
                max_tokens=512,
                required_capabilities=["fast"],
                task_category="fast",
                allow_fallback=True,
            )
            res = await self.model_manager.generate(req)
            raw = res.content.strip()
            match = re.search(r"\{[\s\S]*\}", raw)
            if not match:
                return base
            data = json.loads(match.group(0))
            return NLUAnalysis(
                raw_prompt=prompt,
                intent=str(data.get("intent") or base.intent),
                execution_mode=str(data.get("execution_mode") or base.execution_mode),
                task_category=str(data.get("task_category") or base.task_category),
                resolved_request=str(data.get("resolved_request") or prompt),
                entities=[str(x) for x in data.get("entities", [])],
                constraints=[str(x) for x in data.get("constraints", [])],
                negations=[str(x) for x in data.get("negations", [])] or base.negations,
                conditionals=[str(x) for x in data.get("conditionals", [])] or base.conditionals,
                sub_instructions=[str(x) for x in data.get("sub_instructions", [])],
                is_follow_up=bool(data.get("is_follow_up", base.is_follow_up)),
                requires_clarification=bool(data.get("requires_clarification", False)),
                clarification_question=data.get("clarification_question"),
                required_capabilities=[str(x) for x in data.get("required_capabilities", base.required_capabilities)],
                used_llm=True,
            )
        except Exception:
            return base


nlu_service = NaturalLanguageUnderstandingService()
