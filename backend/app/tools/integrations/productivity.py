"""Productivity integration (notes, task reminders, and approval-gated mail/calendar drafts)."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.agents.base.agent_context import AgentExecutionContext
from app.tools.base import BaseTool
from app.tools.exceptions import ToolValidationError
from app.tools.schemas import ToolDescriptor


class ProductivityTool(BaseTool):
    """Manage user-scoped notes/reminders and prepare approval-gated email/calendar drafts."""

    def __init__(self) -> None:
        self._notes_by_user: dict[str, list[dict[str, Any]]] = {}
        self.descriptor = ToolDescriptor(
            name="productivity_action",
            category="productivity",
            description=(
                "Create or list workspace notes/reminders, or draft calendar events and emails "
                "(consequential send/schedule actions require explicit approval)."
            ),
            capabilities=["notes", "reminders", "draft_email", "calendar_draft", "task_list"],
            input_schema={
                "type": "object",
                "required": ["action"],
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["create_note", "list_notes", "create_reminder", "draft_email", "create_calendar_event"],
                    },
                    "title": {"type": "string", "maxLength": 200},
                    "content": {"type": "string", "maxLength": 5000},
                    "recipient": {"type": "string", "maxLength": 200},
                    "scheduled_for": {"type": "string", "maxLength": 64},
                },
            },
            output_schema={"type": "object"},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=False,
            integration_name="productivity",
            consequential_actions=["draft_email", "create_calendar_event"],
        )

    def requires_runtime_approval(self, arguments: dict[str, Any]) -> tuple[bool, str | None]:
        action = str(arguments.get("action", ""))
        if action in ("draft_email", "create_calendar_event"):
            return True, f"Productivity action '{action}' affects external communication/calendar and requires approval."
        return False, None

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        action = str(arguments["action"])
        user_key = context.user_id or "default"
        bucket = self._notes_by_user.setdefault(user_key, [])

        if action == "list_notes":
            return {"action": "list_notes", "count": len(bucket), "items": list(reversed(bucket))[:50]}

        title = str(arguments.get("title") or "").strip()
        content = str(arguments.get("content") or "").strip()
        if not title:
            raise ToolValidationError(f"'title' is required for '{action}'.", tool_name="productivity_action")

        if action in ("create_note", "create_reminder"):
            item = {
                "id": str(uuid4()),
                "kind": "reminder" if action == "create_reminder" else "note",
                "title": title,
                "content": content,
                "scheduled_for": arguments.get("scheduled_for"),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            bucket.append(item)
            return {"action": action, "created": True, "item": item}

        if action == "draft_email":
            recipient = str(arguments.get("recipient") or "").strip()
            if not recipient or "@" not in recipient:
                raise ToolValidationError("A valid 'recipient' email address is required.", tool_name="productivity_action")
            return {
                "action": "draft_email",
                "status": "draft_ready_for_dispatch",
                "recipient": recipient,
                "subject": title,
                "body": content,
                "note": "No external SMTP/OAuth mailbox provider is configured; prepared validated draft.",
            }

        if action == "create_calendar_event":
            scheduled_for = str(arguments.get("scheduled_for") or "").strip()
            if not scheduled_for:
                raise ToolValidationError("'scheduled_for' timestamp is required.", tool_name="productivity_action")
            return {
                "action": "create_calendar_event",
                "status": "scheduled_draft_prepared",
                "title": title,
                "scheduled_for": scheduled_for,
                "description": content,
            }

        raise ToolValidationError(f"Unsupported productivity action '{action}'.", tool_name="productivity_action")
