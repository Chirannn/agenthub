"""Conversation Context Service managing history, image references, and context budgets."""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.ai.base import AIMessage
from app.memory.manager import context_engine
from app.memory.summarizer import conversation_summarizer
from app.vision.storage import image_store


@dataclass(slots=True)
class ConversationContextPackage:
    """Structured context separated by source (history, summary, images, memory, project)."""

    conversation_id: str | None
    history_messages: list[AIMessage] = field(default_factory=list)
    conversation_summary: str = ""
    active_image_ids: list[str] = field(default_factory=list)
    memory_snippets: list[str] = field(default_factory=list)
    project_key: str | None = None
    topic_shifted: bool = False
    estimated_tokens: int = 0


class ConversationContextService:
    """Builds clean, token-budgeted conversation context with multimodal reference tracking."""

    def __init__(self) -> None:
        self._conv_images: dict[str, list[str]] = {}

    def clear(self) -> None:
        self._conv_images.clear()

    def bind_images(self, conversation_id: str, image_ids: list[str]) -> None:
        """Associate image IDs with a conversation for follow-up visual QA."""
        if not conversation_id or not image_ids:
            return
        existing = self._conv_images.setdefault(conversation_id, [])
        for img_id in image_ids:
            if img_id not in existing:
                existing.append(img_id)

    def get_conversation_images(self, conversation_id: str, *, user_id: str) -> list[str]:
        """Return authorized image IDs previously attached in this conversation."""
        bound = list(self._conv_images.get(conversation_id, []))
        # Also include any images recorded in image_store with matching conversation_id
        for rec in image_store.list_user_images(user_id=user_id, conversation_id=conversation_id):
            if not rec.get("is_processed_output") and rec["image_id"] not in bound:
                bound.append(rec["image_id"])
        # Filter to only images still owned & present
        verified: list[str] = []
        for img_id in bound:
            try:
                image_store.get_record(img_id, user_id=user_id)
                verified.append(img_id)
            except Exception:
                continue
        return verified

    @staticmethod
    def detect_topic_transition(previous_messages: list[AIMessage], current_prompt: str) -> bool:
        """Detect if the user has started an unrelated new topic."""
        if not previous_messages:
            return False
        cur_words = {w for w in current_prompt.lower().split() if len(w) > 3}
        if not cur_words:
            return False
        # Follow-up pronouns/cues mean same topic
        if any(
            tok in current_prompt.lower().split()
            for tok in ("it", "that", "this", "they", "them", "its", "shorter", "longer", "second", "first", "compare")
        ):
            return False
        prev_text = " ".join(m.content.lower() for m in previous_messages[-2:])
        prev_words = {w for w in prev_text.split() if len(w) > 3}
        if not prev_words:
            return False
        overlap = len(cur_words & prev_words)
        return overlap == 0 and len(cur_words) >= 4

    async def build_context(
        self,
        *,
        user_id: str,
        current_prompt: str,
        conversation_id: str | None = None,
        explicit_image_ids: list[str] | None = None,
        project_key: str | None = None,
        allow_memory_read: bool = True,
        token_budget: int = 4000,
        max_history_messages: int = 16,
        session: AsyncSession | None = None,
    ) -> ConversationContextPackage:
        """Assemble separated, budgeted context without polluting prompts with irrelevant memories."""
        history_msgs: list[AIMessage] = []
        summary_text = ""

        if conversation_id:
            try:
                conv = conversation_summarizer.get_conversation(conversation_id, user_id=user_id)
                summary_text = str(conv.get("summary") or "")
                raw_msgs = conv.get("messages", [])
                # Keep most recent messages within token budget
                char_budget = token_budget * 4
                used_chars = len(summary_text)
                selected: list[AIMessage] = []
                for m in reversed(raw_msgs[-max_history_messages:]):
                    role = str(m.get("role", "user"))
                    content = str(m.get("content", ""))
                    if not content.strip():
                        continue
                    if role not in ("user", "assistant", "system"):
                        role = "user"
                    if used_chars + len(content) > char_budget and selected:
                        break
                    selected.append(AIMessage(role=role, content=content))
                    used_chars += len(content)
                selected.reverse()
                history_msgs = selected
            except Exception:
                history_msgs = []

        # Image context: explicit attachments take precedence, else retain conversation images for follow-ups
        active_images = list(explicit_image_ids or [])
        if conversation_id and active_images:
            self.bind_images(conversation_id, active_images)
        elif conversation_id and not active_images:
            active_images = self.get_conversation_images(conversation_id, user_id=user_id)

        topic_shifted = self.detect_topic_transition(history_msgs, current_prompt)

        # Only retrieve persistent memories if enabled, relevant, and deduplicated
        memory_snippets: list[str] = []
        seen_mem: set[str] = set()
        if allow_memory_read and user_id and not topic_shifted:
            try:
                pkg = await context_engine.build_context_package(
                    query=current_prompt,
                    user_id=user_id,
                    agent_slug="manager",
                    conversation_id=conversation_id,
                    project_key=project_key,
                    token_budget=500,
                    limit=4,
                    session=session,
                )
                for mem in pkg.memories:
                    rel = float(getattr(mem, "relevance_score", 0.0) or 0.0)
                    norm = " ".join((mem.content or "").lower().split())
                    if norm and norm not in seen_mem and (rel >= 0.25 or mem.content):
                        seen_mem.add(norm)
                        memory_snippets.append(mem.content)
            except Exception:
                memory_snippets = []

        est_tokens = (
            len(summary_text)
            + sum(len(m.content) for m in history_msgs)
            + sum(len(s) for s in memory_snippets)
        ) // 4

        return ConversationContextPackage(
            conversation_id=conversation_id,
            history_messages=history_msgs,
            conversation_summary=summary_text,
            active_image_ids=active_images,
            memory_snippets=memory_snippets,
            project_key=project_key,
            topic_shifted=topic_shifted,
            estimated_tokens=est_tokens,
        )


conversation_context_service = ConversationContextService()
