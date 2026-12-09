"""API v1 router aggregating all versioned endpoints."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    agents,
    analytics,
    auth,
    autonomy,
    changes,
    chat,
    conversations,
    evaluations,
    health,
    images,
    improvements,
    integrations,
    intelligence,
    mcp,
    memory,
    models,
    notifications,
    organizations,
    performance,
    preferences,
    projects,
    providers,
    reasoning,
    search,
    system,
    tasks,
    tools,
    ws,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(system.router)
api_router.include_router(providers.router)
api_router.include_router(models.router)
api_router.include_router(agents.router)
api_router.include_router(tasks.router)
api_router.include_router(reasoning.router)
api_router.include_router(autonomy.router)
api_router.include_router(evaluations.router)
api_router.include_router(performance.router)
api_router.include_router(improvements.router)
api_router.include_router(changes.router)
api_router.include_router(intelligence.router)
api_router.include_router(preferences.router)
api_router.include_router(projects.router)
api_router.include_router(notifications.router)
api_router.include_router(search.router)
api_router.include_router(analytics.router)
api_router.include_router(organizations.router)
api_router.include_router(admin.router)
api_router.include_router(memory.router)
api_router.include_router(conversations.router)
api_router.include_router(chat.router)
api_router.include_router(images.router)
api_router.include_router(tools.router)
api_router.include_router(integrations.router)
api_router.include_router(mcp.router)
api_router.include_router(auth.router)
api_router.include_router(ws.router)
