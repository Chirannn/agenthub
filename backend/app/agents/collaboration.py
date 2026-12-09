"""Structured Multi-Agent Collaboration Patterns with bounded handoffs and conflict detection."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base.agent_context import AgentExecutionContext
from app.agents.communication import agent_message_bus

COLLABORATION_PAIRS: dict[str, tuple[str, str, str]] = {
    "manager_planner": ("manager", "planner", "Objective understanding and adaptive DAG planning"),
    "research_analysis": ("research", "analysis", "Information gathering and critical evaluation"),
    "analysis_coding": ("analysis", "coding", "Problem analysis and implementation planning"),
    "coding_verification": ("coding", "verification", "Implementation testing and defect detection"),
    "writing_verification": ("writing", "verification", "Document quality and completeness checks"),
    "tool_manager": ("tools", "manager", "External operation planning and execution monitoring"),
    "memory_all": ("memory", "all", "Relevant context retrieval and continuity"),
}


@dataclass(slots=True)
class CollaborationHandoff:
    """Validated handoff record between an allowed specialist pair."""

    pattern: str
    sender_agent: str
    receiver_agent: str
    ownership: str
    conflict_detected: bool = False
    conflict_detail: str | None = None


class MultiAgentCollaborationCoordinator:
    """Coordinates structured, bounded collaboration without noisy all-to-all chatter."""

    def __init__(self, max_handoffs_per_task: int = 24) -> None:
        self.max_handoffs_per_task = max_handoffs_per_task
        self._task_handoff_counts: dict[str, int] = {}

    def reset(self) -> None:
        self._task_handoff_counts.clear()

    @staticmethod
    def resolve_pattern(sender_agent: str, receiver_agent: str) -> str | None:
        if sender_agent == "memory" or receiver_agent == "memory":
            return "memory_all"
        pair = {sender_agent, receiver_agent}
        for name, (a, b, _) in COLLABORATION_PAIRS.items():
            if pair == {a, b}:
                return name
        return None

    @staticmethod
    def detect_output_conflicts(agent_results: dict[str, dict[str, Any]]) -> list[str]:
        """Detect conflicting statuses or claims across specialist outputs."""
        conflicts: list[str] = []
        completed_steps = [
            (sid, res.get("output", {}))
            for sid, res in agent_results.items()
            if res.get("status") == "completed"
        ]
        if not completed_steps:
            return conflicts

        # Check coding test failure vs optimistic summary
        for sid, out in completed_steps:
            test_res = out.get("test_results") if isinstance(out, dict) else None
            if isinstance(test_res, dict) and test_res.get("executed") and not test_res.get("passed"):
                summary = str(out.get("summary", "")).lower()
                if "passed" in summary or "all good" in summary:
                    conflicts.append(f"Step '{sid}' summary claims pass despite failed test_results.")
        return conflicts

    async def handoff(
        self,
        *,
        sender_agent: str,
        receiver_agent: str,
        summary: str,
        payload: dict[str, Any],
        context: AgentExecutionContext,
        session: AsyncSession | None = None,
    ) -> CollaborationHandoff | None:
        task_key = context.task_id or context.execution_id
        count = self._task_handoff_counts.get(task_key, 0)
        if count >= self.max_handoffs_per_task:
            return None

        pattern = self.resolve_pattern(sender_agent, receiver_agent) or "manager_coordinated"
        self._task_handoff_counts[task_key] = count + 1
        await agent_message_bus.send(
            sender_agent=sender_agent,
            receiver_agent=receiver_agent,
            message_type=f"handoff.{pattern}",
            payload={"summary": summary, **payload},
            context=context,
            session=session,
        )
        return CollaborationHandoff(
            pattern=pattern,
            sender_agent=sender_agent,
            receiver_agent=receiver_agent,
            ownership=receiver_agent,
        )


collaboration_coordinator = MultiAgentCollaborationCoordinator()
