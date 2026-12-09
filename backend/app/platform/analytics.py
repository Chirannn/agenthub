"""Real-data Analytics Service covering tasks, agents, tools, AI usage, and workflows."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.autonomy.performance import agent_performance_manager
from app.autonomy.recovery import recovery_engine
from app.orchestration.engine import get_orchestration_engine
from app.platform.rbac import is_admin_role
from app.services.ai_usage_service import ai_usage_service
from app.tools.manager import tool_manager


class AnalyticsService:
    """Computes measurable platform analytics strictly from actual backend telemetry."""

    @staticmethod
    def _filter_tasks(
        tasks: list[dict[str, Any]],
        *,
        project_id: str | None = None,
        agent_slug: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for t in tasks:
            perms = t.get("permissions") or {}
            if project_id and str(perms.get("project_key") or perms.get("project_id") or "") != project_id:
                continue
            if agent_slug and agent_slug not in (t.get("assigned_agents") or []):
                continue
            created_at = str((t.get("timestamps") or {}).get("created_at", ""))
            if date_from and created_at and created_at < date_from:
                continue
            if date_to and created_at and created_at > date_to:
                continue
            out.append(t)
        return out

    async def get_task_analytics(
        self,
        *,
        user_id: str,
        user_role: str = "standard_user",
        project_id: str | None = None,
        agent_slug: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        scope_uid = None if is_admin_role(user_role) else user_id
        raw_tasks = await get_orchestration_engine().list_tasks(user_id=scope_uid)
        tasks = self._filter_tasks(
            raw_tasks,
            project_id=project_id,
            agent_slug=agent_slug,
            date_from=date_from,
            date_to=date_to,
        )
        total = len(tasks)
        completed = sum(1 for t in tasks if t.get("execution_status") == "completed")
        failed = sum(1 for t in tasks if t.get("execution_status") == "failed")
        cancelled = sum(1 for t in tasks if t.get("execution_status") == "cancelled")
        durations = [
            float((t.get("resource_usage") or {}).get("duration_ms", 0.0))
            for t in tasks
            if (t.get("resource_usage") or {}).get("duration_ms") is not None
        ]
        avg_duration_ms = round(sum(durations) / len(durations), 2) if durations else 0.0
        parallel_tasks = sum(
            1
            for t in tasks
            if len({s.get("parallel_group") for s in (t.get("subtasks") or [])}) < len(t.get("subtasks") or [])
        )
        ver_passed = sum(
            1
            for t in tasks
            if (t.get("verification_result") or {}).get("verification_status") in ("PASS", "PASS_WITH_WARNINGS")
        )
        ver_total = sum(1 for t in tasks if t.get("verification_result") is not None)
        return {
            "total_tasks": total,
            "completed_tasks": completed,
            "failed_tasks": failed,
            "cancelled_tasks": cancelled,
            "avg_completion_duration_ms": avg_duration_ms,
            "parallel_execution_frequency": round(parallel_tasks / total, 3) if total > 0 else 0.0,
            "verification_pass_rate": round(ver_passed / ver_total, 3) if ver_total > 0 else 1.0,
        }

    def get_agent_analytics(self, *, agent_slug: str | None = None) -> dict[str, Any]:
        agents = agent_performance_manager.list_agent_metrics()
        if agent_slug:
            agents = [a for a in agents if a["agent_slug"] == agent_slug]
        return {
            "agents": agents,
            "workflow_metrics": agent_performance_manager.get_workflow_metrics(),
            "recovery_statistics": recovery_engine.get_statistics(),
        }

    def get_tool_analytics(self, *, user_id: str, user_role: str = "standard_user") -> dict[str, Any]:
        scope_uid = None if is_admin_role(user_role) else user_id
        history = tool_manager.audit.get_history(user_id=scope_uid, limit=200)
        total = len(history)
        succeeded = sum(1 for h in history if h.get("status") == "completed")
        failed = sum(1 for h in history if h.get("status") in ("failed", "timeout", "blocked"))
        freq: dict[str, int] = {}
        for h in history:
            name = str(h.get("tool_name", "unknown"))
            freq[name] = freq.get(name, 0) + 1
        top_tools = sorted(
            [{"tool_name": k, "count": v} for k, v in freq.items()],
            key=lambda x: x["count"],
            reverse=True,
        )
        return {
            "total_executions": total,
            "successful_executions": succeeded,
            "failed_executions": failed,
            "top_tools": top_tools[:10],
        }

    async def get_usage_analytics(self, *, session: AsyncSession | None = None) -> dict[str, Any]:
        return await ai_usage_service.get_summary(session=session, limit=100)

    async def get_overview(
        self,
        *,
        user_id: str,
        user_role: str = "standard_user",
        project_id: str | None = None,
        agent_slug: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        session: AsyncSession | None = None,
    ) -> dict[str, Any]:
        tasks = await self.get_task_analytics(
            user_id=user_id,
            user_role=user_role,
            project_id=project_id,
            agent_slug=agent_slug,
            date_from=date_from,
            date_to=date_to,
        )
        agents = self.get_agent_analytics(agent_slug=agent_slug)
        tools = self.get_tool_analytics(user_id=user_id, user_role=user_role)
        usage = await self.get_usage_analytics(session=session)
        return {
            "tasks": tasks,
            "agents": agents,
            "tools": tools,
            "usage": usage,
        }


analytics_service = AnalyticsService()
