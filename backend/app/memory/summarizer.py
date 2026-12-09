"""Incremental conversation summarizer preserving constraints, decisions, and questions."""

from datetime import datetime, timezone
import json
import re
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.integrations.ai.base import AIMessage, AIRequest
from app.integrations.ai.manager import AIModelManager, get_model_manager
from app.memory.exceptions import MemoryNotFoundError
from app.memory.privacy import assert_user_ownership, sanitize_untrusted_text
from app.models.conversation import Conversation, Message

logger = get_logger("agenthub.memory.summarizer")


class ConversationSummarizer:
    """Maintains and incrementally updates conversation summaries without losing constraints."""

    def __init__(self, model_manager: AIModelManager | None = None) -> None:
        self._conversations: dict[str, dict[str, Any]] = {}
        self._model_manager = model_manager

    def clear(self) -> None:
        self._conversations.clear()

    def create_conversation(
        self,
        *,
        user_id: str,
        title: str,
        project_key: str | None = None,
        initial_messages: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        cid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        msgs = [
            {
                "id": str(uuid4()),
                "role": m.get("role", "user"),
                "content": sanitize_untrusted_text(m.get("content", "")),
                "created_at": now,
            }
            for m in (initial_messages or [])
            if m.get("content", "").strip()
        ]
        conv = {
            "conversation_id": cid,
            "user_id": user_id,
            "title": title.strip(),
            "status": "active",
            "project_key": project_key,
            "messages": msgs,
            "summary": "",
            "decisions": [],
            "constraints": [],
            "unresolved_questions": [],
            "last_summarized_index": 0,
            "summary_updated_at": None,
            "created_at": now,
        }
        self._conversations[cid] = conv
        return dict(conv)

    def append_message(self, conversation_id: str, *, user_id: str, role: str, content: str) -> dict[str, Any]:
        conv = self._conversations.get(conversation_id)
        if conv is None:
            raise MemoryNotFoundError(f"Conversation '{conversation_id}' not found.")
        assert_user_ownership(conv.get("user_id"), user_id)
        msg = {
            "id": str(uuid4()),
            "role": role,
            "content": sanitize_untrusted_text(content),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        conv["messages"].append(msg)
        return msg

    def list_conversations(self, *, user_id: str) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in c.items() if k != "messages"} | {"message_count": len(c["messages"])}
            for c in self._conversations.values()
            if c.get("user_id") == user_id
        ]

    def get_conversation(self, conversation_id: str, *, user_id: str) -> dict[str, Any]:
        conv = self._conversations.get(conversation_id)
        if conv is None:
            raise MemoryNotFoundError(f"Conversation '{conversation_id}' not found.")
        assert_user_ownership(conv.get("user_id"), user_id)
        return dict(conv)

    def update_conversation(
        self,
        conversation_id: str,
        *,
        user_id: str,
        title: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        conv = self._conversations.get(conversation_id)
        if conv is None:
            raise MemoryNotFoundError(f"Conversation '{conversation_id}' not found.")
        assert_user_ownership(conv.get("user_id"), user_id)
        if title is not None:
            conv["title"] = title.strip()
        if status in ("active", "archived"):
            conv["status"] = status
        return {k: v for k, v in conv.items() if k != "messages"} | {"message_count": len(conv["messages"])}

    def delete_conversation(self, conversation_id: str, *, user_id: str) -> bool:
        """Delete a single owned conversation from runtime state."""
        conv = self._conversations.get(conversation_id)
        if conv is None:
            raise MemoryNotFoundError(f"Conversation '{conversation_id}' not found.")
        assert_user_ownership(conv.get("user_id"), user_id)
        del self._conversations[conversation_id]
        return True

    def export_user_conversations(self, *, user_id: str) -> list[dict[str, Any]]:
        """Return full conversation objects owned by user_id for data export."""
        return [dict(c) for c in self._conversations.values() if c.get("user_id") == user_id]

    def delete_user_conversations(self, *, user_id: str) -> int:
        """Delete all runtime conversations owned by user_id."""
        owned_ids = [cid for cid, c in self._conversations.items() if c.get("user_id") == user_id]
        for cid in owned_ids:
            self._conversations.pop(cid, None)
        return len(owned_ids)

    def get_summary(self, conversation_id: str, *, user_id: str) -> dict[str, Any]:
        conv = self._conversations.get(conversation_id)
        if conv is None:
            raise MemoryNotFoundError(f"Conversation '{conversation_id}' not found.")
        assert_user_ownership(conv.get("user_id"), user_id)
        return {
            "conversation_id": conv["conversation_id"],
            "title": conv["title"],
            "project_key": conv.get("project_key"),
            "summary": conv.get("summary") or "No summary generated yet.",
            "decisions": list(conv.get("decisions", [])),
            "constraints": list(conv.get("constraints", [])),
            "unresolved_questions": list(conv.get("unresolved_questions", [])),
            "message_count": len(conv.get("messages", [])),
            "summarized_message_count": int(conv.get("last_summarized_index", 0)),
            "summary_updated_at": conv.get("summary_updated_at"),
        }

    @staticmethod
    def _extractive_incremental_summary(
        previous_summary: str,
        new_messages: list[dict[str, Any]],
        prev_decisions: list[str],
        prev_constraints: list[str],
        prev_questions: list[str],
    ) -> tuple[str, list[str], list[str], list[str]]:
        """Deterministic incremental summarizer preserving constraints, decisions, and questions."""
        decisions = list(prev_decisions)
        constraints = list(prev_constraints)
        questions = [q for q in prev_questions if q]
        bullet_lines: list[str] = []

        for msg in new_messages:
            text = str(msg.get("content", "")).strip()
            if not text:
                continue
            lower = text.lower()
            role = msg.get("role", "user")
            if any(k in lower for k in ("must ", "never ", "constraint", "do not ", "require ", "only ")):
                if text not in constraints:
                    constraints.append(text[:240])
            if any(k in lower for k in ("decided", "decision", "agreed", "chosen", "use ")):
                if text not in decisions:
                    decisions.append(text[:240])
            if "?" in text and role == "user":
                if text not in questions:
                    questions.append(text[:240])
            bullet_lines.append(f"{role}: {text[:160]}")

        combined_new = " | ".join(bullet_lines)
        if previous_summary:
            summary = f"{previous_summary}\nIncremental update: {combined_new}" if combined_new else previous_summary
        else:
            summary = combined_new or "Empty conversation."
        return summary[:2000], decisions[-15:], constraints[-15:], questions[-10:]

    async def summarize_incremental(
        self,
        conversation_id: str,
        *,
        user_id: str,
        use_llm: bool = True,
        session: AsyncSession | None = None,
    ) -> dict[str, Any]:
        """Incrementally summarize unsummarized messages while preserving instructions and constraints."""
        conv = self._conversations.get(conversation_id)
        if conv is None and session is not None:
            try:
                res = await session.execute(select(Conversation).where(Conversation.id == UUID(conversation_id)))
                row = res.scalar_one_or_none()
                if row is not None:
                    assert_user_ownership(str(row.user_id), user_id)
                    msg_res = await session.execute(
                        select(Message).where(Message.conversation_id == row.id).order_by(Message.created_at)
                    )
                    db_msgs = [
                        {"id": str(m.id), "role": m.role, "content": m.content}
                        for m in msg_res.scalars().all()
                    ]
                    last_idx = 0
                    if row.last_summarized_message_id:
                        for i, m in enumerate(db_msgs):
                            if m["id"] == str(row.last_summarized_message_id):
                                last_idx = i + 1
                                break
                    conv = {
                        "conversation_id": str(row.id),
                        "user_id": str(row.user_id),
                        "title": row.title,
                        "project_key": row.project_key,
                        "messages": db_msgs,
                        "summary": row.summary or "",
                        "decisions": list(row.decisions_json or []),
                        "constraints": list(row.constraints_json or []),
                        "unresolved_questions": list(row.unresolved_questions_json or []),
                        "last_summarized_index": last_idx,
                        "summary_updated_at": row.summary_updated_at.isoformat() if row.summary_updated_at else None,
                    }
                    self._conversations[conversation_id] = conv
            except Exception as exc:
                logger.debug("DB conversation lookup skipped: %s", exc)

        if conv is None:
            raise MemoryNotFoundError(f"Conversation '{conversation_id}' not found.")
        assert_user_ownership(conv.get("user_id"), user_id)

        all_msgs = conv.get("messages", [])
        start_idx = int(conv.get("last_summarized_index", 0))
        delta_msgs = all_msgs[start_idx:]

        if not delta_msgs and conv.get("summary"):
            return self.get_summary(conversation_id, user_id=user_id)

        prev_summary = conv.get("summary") or ""
        decisions = list(conv.get("decisions", []))
        constraints = list(conv.get("constraints", []))
        questions = list(conv.get("unresolved_questions", []))

        llm_succeeded = False
        if use_llm and delta_msgs:
            try:
                mgr = self._model_manager or get_model_manager()
                prompt = (
                    "Incrementally update this conversation summary as a JSON object with keys: "
                    "summary (string), decisions (list[str]), constraints (list[str]), unresolved_questions (list[str]).\n"
                    f"Previous Summary: {prev_summary or 'None'}\n"
                    f"Existing Constraints: {constraints}\n"
                    f"New Messages: {delta_msgs}"
                )
                resp = await mgr.generate(
                    AIRequest(
                        messages=[AIMessage(role="user", content=prompt)],
                        system_instruction="Preserve all explicit user constraints, decisions, and open questions accurately.",
                        temperature=0.1,
                        max_tokens=1024,
                        agent_slug="memory",
                    )
                )
                match = re.search(r"\{[\s\S]*\}", resp.content)
                if match:
                    parsed = json.loads(match.group(0))
                    prev_summary = str(parsed.get("summary") or prev_summary)
                    decisions = list(parsed.get("decisions") or decisions)
                    constraints = list(parsed.get("constraints") or constraints)
                    questions = list(parsed.get("unresolved_questions") or questions)
                    llm_succeeded = True
            except Exception:
                llm_succeeded = False

        if not llm_succeeded:
            prev_summary, decisions, constraints, questions = self._extractive_incremental_summary(
                prev_summary, delta_msgs, decisions, constraints, questions
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        conv["summary"] = prev_summary
        conv["decisions"] = decisions
        conv["constraints"] = constraints
        conv["unresolved_questions"] = questions
        conv["last_summarized_index"] = len(all_msgs)
        conv["summary_updated_at"] = now_iso

        if session is not None:
            try:
                res = await session.execute(select(Conversation).where(Conversation.id == UUID(conversation_id)))
                row = res.scalar_one_or_none()
                if row is not None:
                    row.summary = prev_summary
                    row.decisions_json = decisions
                    row.constraints_json = constraints
                    row.unresolved_questions_json = questions
                    row.summary_updated_at = datetime.now(timezone.utc)
                    if all_msgs:
                        row.last_summarized_message_id = UUID(all_msgs[-1]["id"])
                    await session.commit()
            except Exception as exc:
                logger.debug("DB conversation summary update skipped: %s", exc)
                await session.rollback()

        return self.get_summary(conversation_id, user_id=user_id)


conversation_summarizer = ConversationSummarizer()
