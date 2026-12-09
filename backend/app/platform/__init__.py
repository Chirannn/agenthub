"""Phase 8 Enterprise Platform, Personalization, Collaboration, and Analytics exports."""

from app.platform.admin import AdminService, admin_service
from app.platform.analytics import AnalyticsService, analytics_service
from app.platform.notifications import NotificationService, notification_service
from app.platform.organizations import OrganizationService, organization_service
from app.platform.preferences import UserPreferencesService, user_preferences_service
from app.platform.projects import ProjectService, project_service
from app.platform.rbac import EnterpriseRole, is_admin_role, is_super_admin_role, normalize_role
from app.platform.search import GlobalSearchService, global_search_service

__all__ = [
    "AdminService",
    "AnalyticsService",
    "EnterpriseRole",
    "GlobalSearchService",
    "NotificationService",
    "OrganizationService",
    "ProjectService",
    "UserPreferencesService",
    "admin_service",
    "analytics_service",
    "global_search_service",
    "is_admin_role",
    "is_super_admin_role",
    "normalize_role",
    "notification_service",
    "organization_service",
    "project_service",
    "user_preferences_service",
]
