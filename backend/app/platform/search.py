"""Permission-aware Global Search across conversations, tasks, projects, memories, files, agents, tools, and proposals."""

from typing import Any

from pydantic import BaseModel

from app.agents.base.agent_registry import get_agent_registry
from app.improvement.manager import self_improvement_manager
from app.memory.ingestion import memory_ingestion_engine
from app.memory.summarizer import conversation_summarizer
from app.orchestration.engine import get_orchestration_engine
from app.platform.projects import project_service
from app.platform.rbac import is_admin_role
from app.tools.manager import tool_manager


class SearchHit(BaseModel):
    category: str
    resource_id: str
    title: str
    excerpt: str
    route: str
    metadata: dict[str, Any] = {}


class SearchResponse(BaseModel):
    query: str
    total: int
    limit: int
    offset: int
    results: list[SearchHit]


class GlobalSearchService:
    """Unified search respecting user, project, and admin authorization boundaries."""

    async def search(
        self,
        *,
        query: str,
        user_id: str,
        user_role: str = "standard_user",
        category: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> SearchResponse:
        q = query.strip().lower()
        hits: list[SearchHit] = []
        allowed_cats = {category} if category else {
            "projects",
            "tasks",
            "conversations",
            "memories",
            "agents",
            "tools",
            "improvements",
            "files",
        }

        if "projects" in allowed_cats:
            for proj in project_service.list_projects(user_id=user_id, user_role=user_role, include_archived=True):
                if q in proj.name.lower() or q in proj.description.lower() or q in proj.summary.lower():
                    hits.append(
                        SearchHit(
                            category="projects",
                            resource_id=proj.project_id,
                            title=proj.name,
                            excerpt=(proj.description or proj.summary or "Project workspace")[:160],
                            route="/projects",
                            metadata={"status": proj.status},
                        )
                    )

        if "tasks" in allowed_cats:
            for task in await get_orchestration_engine().list_tasks(user_id=user_id):
                title = str(task.get("task_objective") or task.get("original_user_request", ""))
                body = f"{title} {task.get('final_response', '')}".lower()
                if q in body:
                    hits.append(
                        SearchHit(
                            category="tasks",
                            resource_id=str(task["task_id"]),
                            title=title[:120],
                            excerpt=str(task.get("final_response") or task.get("current_stage", ""))[:160],
                            route="/tasks",
                            metadata={"status": task.get("execution_status")},
                        )
                    )

        if "conversations" in allowed_cats:
            for conv in conversation_summarizer.list_conversations(user_id=user_id):
                title = str(conv.get("title", "Conversation"))
                summary = str(conv.get("summary") or "")
                if q in title.lower() or q in summary.lower():
                    hits.append(
                        SearchHit(
                            category="conversations",
                            resource_id=str(conv["conversation_id"]),
                            title=title,
                            excerpt=(summary or f"{conv.get('message_count', 0)} message(s)")[:160],
                            route="/workspace",
                            metadata={"project_key": conv.get("project_key")},
                        )
                    )

        if "memories" in allowed_cats:
            for rec in memory_ingestion_engine.get_user_records(user_id):
                content = str(rec.get("content", ""))
                if q in content.lower():
                    hits.append(
                        SearchHit(
                            category="memories",
                            resource_id=str(rec.get("id", "")),
                            title=f"Memory ({rec.get('memory_type', 'semantic')})",
                            excerpt=content[:160],
                            route="/memory",
                            metadata={"project_key": rec.get("project_key")},
                        )
                    )

        if "agents" in allowed_cats:
            for ag in get_agent_registry().list_agents():
                d = ag.descriptor
                blob = f"{d.name} {d.slug} {d.role} {d.description} {' '.join(d.capabilities)}".lower()
                if q in blob:
                    hits.append(
                        SearchHit(
                            category="agents",
                            resource_id=d.slug,
                            title=d.name,
                            excerpt=d.description[:160],
                            route=f"/agents/{d.slug}",
                            metadata={"enabled": ag.enabled},
                        )
                    )

        if "tools" in allowed_cats:
            for tool in tool_manager.list_tools():
                blob = f"{tool.name} {tool.category} {tool.description} {' '.join(tool.capabilities)}".lower()
                if q in blob:
                    hits.append(
                        SearchHit(
                            category="tools",
                            resource_id=tool.name,
                            title=tool.name,
                            excerpt=tool.description[:160],
                            route="/tools",
                            metadata={"category": tool.category},
                        )
                    )

        if "improvements" in allowed_cats and is_admin_role(user_role):
            for prop in self_improvement_manager.list_proposals():
                if q in prop.title.lower() or q in prop.problem_description.lower():
                    hits.append(
                        SearchHit(
                            category="improvements",
                            resource_id=prop.change_id,
                            title=prop.title,
                            excerpt=prop.problem_description[:160],
                            route="/improvements",
                            metadata={"approval_status": prop.approval_status},
                        )
                    )

        if "files" in allowed_cats:
            for proj in project_service.list_projects(user_id=user_id, user_role=user_role, include_archived=True):
                for fname in proj.files:
                    if q in fname.lower():
                        hits.append(
                            SearchHit(
                                category="files",
                                resource_id=f"{proj.project_id}:{fname}",
                                title=fname,
                                excerpt=f"Project file in {proj.name}",
                                route="/projects",
                                metadata={"project_id": proj.project_id},
                            )
                        )

        total = len(hits)
        sliced = hits[offset : offset + limit]
        return SearchResponse(query=query, total=total, limit=limit, offset=offset, results=sliced)


global_search_service = GlobalSearchService()
