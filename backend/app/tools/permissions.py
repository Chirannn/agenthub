"""Tool permission validation and explicit human-approval workflow manager."""

from collections import deque
from datetime import datetime, timezone
from typing import Any

from app.agents.base.agent_context import AgentExecutionContext
from app.tools.base import BaseTool
from app.tools.exceptions import ToolApprovalRequiredError, ToolPermissionError
from app.tools.schemas import ToolApprovalItem
from app.tools.validation import redact_secrets


class PermissionManager:
    """Enforces least-privilege tool policies, user overrides, and explicit approvals."""

    def __init__(self, max_approvals: int = 200) -> None:
        self._approvals: dict[str, ToolApprovalItem] = {}
        self._approval_order: deque[str] = deque(maxlen=max_approvals)
        self._user_blocked_tools: dict[str, set[str]] = {}

    def block_tool_for_user(self, user_id: str, tool_name: str) -> None:
        self._user_blocked_tools.setdefault(user_id, set()).add(tool_name)

    def unblock_tool_for_user(self, user_id: str, tool_name: str) -> None:
        if user_id in self._user_blocked_tools:
            self._user_blocked_tools[user_id].discard(tool_name)

    def is_tool_blocked_for_user(self, user_id: str | None, tool_name: str) -> bool:
        if not user_id:
            return False
        return tool_name in self._user_blocked_tools.get(user_id, set())

    def missing_permissions(self, tool: BaseTool, context: AgentExecutionContext) -> list[str]:
        """Return list of unmet permissions without mutating state."""
        desc = tool.descriptor
        if desc.name in context.permissions.approved_tools:
            return []

        missing: list[str] = []
        for perm in desc.required_permissions:
            if perm == "allow_sandbox_exec":
                if not context.permissions.allow_sandbox_exec:
                    missing.append(perm)
            elif perm == "allow_web_search":
                if not (context.permissions.allow_web_search or context.permissions.allow_external_tools):
                    missing.append(perm)
            elif perm == "allow_external_tools":
                if not context.permissions.allow_external_tools:
                    missing.append(perm)
            elif not getattr(context.permissions, perm, False):
                missing.append(perm)
        return missing

    def authorize_or_raise(
        self,
        tool: BaseTool,
        arguments: dict[str, Any],
        *,
        context: AgentExecutionContext,
        explicitly_approved: bool = False,
        approval_id: str | None = None,
    ) -> str:
        """Validate tool enablement, context permissions, and runtime approval requirements.

        Returns approval_status: 'not_required' | 'approved'.
        """
        desc = tool.descriptor
        if not desc.is_enabled:
            raise ToolPermissionError(
                f"Tool '{desc.name}' is currently disabled by administrator policy.",
                tool_name=desc.name,
            )

        if self.is_tool_blocked_for_user(context.user_id, desc.name):
            raise ToolPermissionError(
                f"Tool '{desc.name}' is blocked for user policy.",
                tool_name=desc.name,
            )

        if approval_id:
            approved_item = self._approvals.get(approval_id)
            if (
                approved_item
                and approved_item.tool_name == desc.name
                and approved_item.status == "approved"
                and (
                    approved_item.user_id is None
                    or context.user_id is None
                    or approved_item.user_id == context.user_id
                )
            ):
                return "approved"

        # Check explicit pre-approval via context or request flag FIRST if agent-permission is also present
        missing = self.missing_permissions(tool, context)
        if missing and not explicitly_approved:
            raise ToolPermissionError(
                f"Tool '{desc.name}' requires explicit authorization ({', '.join(missing)}).",
                tool_name=desc.name,
                details={"missing_permissions": missing},
            )

        needs_runtime_approval, reason = tool.requires_runtime_approval(arguments)
        has_context_approval = desc.name in context.permissions.approved_tools
        if needs_runtime_approval and not (explicitly_approved or has_context_approval):
            # If permission flags alone authorize non-destructive web search / sandbox when configured in context
            if desc.name == "web_search" and context.permissions.allow_web_search:
                return "approved"
            if desc.name == "sandbox_code_exec" and context.permissions.allow_sandbox_exec:
                return "approved"
            if desc.required_permissions and all(
                bool(getattr(context.permissions, p, False)) for p in desc.required_permissions
            ) and not desc.consequential_actions:
                return "approved"

            req = self.create_approval_request(
                tool_name=desc.name,
                category=desc.category,
                user_id=context.user_id,
                task_id=context.task_id,
                reason=reason or f"Tool '{desc.name}' requires human approval.",
                arguments=arguments,
            )
            raise ToolApprovalRequiredError(
                f"Approval required before executing '{desc.name}': {req.reason}",
                tool_name=desc.name,
                approval_id=req.approval_id,
                details={"approval_id": req.approval_id, "reason": req.reason},
            )

        return "approved" if needs_runtime_approval else "not_required"

    def create_approval_request(
        self,
        *,
        tool_name: str,
        category: str,
        user_id: str | None,
        task_id: str | None,
        reason: str,
        arguments: dict[str, Any],
    ) -> ToolApprovalItem:
        """Create and store a pending approval request with redacted argument preview."""
        item = ToolApprovalItem(
            tool_name=tool_name,
            category=category,
            user_id=user_id,
            task_id=task_id,
            reason=reason,
            arguments_preview=redact_secrets(arguments),
        )
        if len(self._approval_order) == self._approval_order.maxlen:
            evicted = self._approval_order.popleft()
            self._approvals.pop(evicted, None)
        self._approvals[item.approval_id] = item
        self._approval_order.append(item.approval_id)
        return item

    def get_approval(self, approval_id: str) -> ToolApprovalItem | None:
        return self._approvals.get(approval_id)

    def list_approvals(
        self,
        *,
        user_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[ToolApprovalItem]:
        items: list[ToolApprovalItem] = []
        for aid in reversed(self._approval_order):
            item = self._approvals.get(aid)
            if not item:
                continue
            if user_id and item.user_id and item.user_id != user_id:
                continue
            if status and item.status != status:
                continue
            items.append(item)
            if len(items) >= limit:
                break
        return items

    def decide_approval(
        self,
        approval_id: str,
        *,
        decision: str,
        decided_by: str,
        comment: str | None = None,
        is_admin: bool = False,
    ) -> ToolApprovalItem | None:
        item = self._approvals.get(approval_id)
        if item is None:
            return None
        if not is_admin and item.user_id and item.user_id != decided_by:
            raise ToolPermissionError("You do not have permission to decide this approval request.")
        item.status = "approved" if decision == "approved" else "rejected"
        item.decided_by = decided_by
        item.comment = comment
        item.decided_at = datetime.now(timezone.utc).isoformat()
        return item
