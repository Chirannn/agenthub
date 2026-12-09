import { apiClient } from "@/services/apiClient";
import {
  getStoredAccessToken,
  setStoredAccessToken,
  setStoredRefreshToken,
} from "@/services/modelService";
import type {
  AnalyticsOverview,
  ConversationItem,
  NotificationItem,
  OrganizationItem,
  PlatformUser,
  ProjectItem,
  ProjectWorkspaceBundle,
  SearchResponse,
  UserPreferences,
} from "@/types/platform";

function authHeaders() {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export const platformService = {
  async getMe(): Promise<PlatformUser> {
    const { data } = await apiClient.get<PlatformUser>("/auth/me", {
      headers: authHeaders(),
    });
    return data;
  },

  async register(payload: {
    email: string;
    username: string;
    password: string;
    full_name?: string;
  }): Promise<PlatformUser> {
    const { data } = await apiClient.post<PlatformUser>("/auth/register", payload);
    return data;
  },

  async login(email: string, password: string): Promise<PlatformUser> {
    const { data } = await apiClient.post<{
      access_token: string;
      refresh_token?: string;
      user: PlatformUser;
    }>("/auth/login", { email, password });
    setStoredAccessToken(data.access_token);
    if (data.refresh_token) {
      setStoredRefreshToken(data.refresh_token);
    }
    return data.user;
  },

  async getPreferences(): Promise<UserPreferences> {
    const { data } = await apiClient.get<UserPreferences>("/users/me/preferences", {
      headers: authHeaders(),
    });
    return data;
  },

  async updatePreferences(
    payload: Partial<UserPreferences>
  ): Promise<UserPreferences> {
    const { data } = await apiClient.patch<UserPreferences>(
      "/users/me/preferences",
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async confirmInferredPreference(
    key: string,
    accept: boolean
  ): Promise<UserPreferences> {
    const { data } = await apiClient.post<UserPreferences>(
      "/users/me/preferences/confirm-inferred",
      { key, accept },
      { headers: authHeaders() }
    );
    return data;
  },

  async changePassword(current_password: string, new_password: string): Promise<void> {
    await apiClient.post(
      "/users/me/password",
      { current_password, new_password },
      { headers: authHeaders() }
    );
  },

  async listProjects(includeArchived = false): Promise<ProjectItem[]> {
    const { data } = await apiClient.get<ProjectItem[]>("/projects", {
      params: { include_archived: includeArchived },
      headers: authHeaders(),
    });
    return data;
  },

  async createProject(payload: {
    name: string;
    description: string;
    organization_id?: string | null;
  }): Promise<ProjectItem> {
    const { data } = await apiClient.post<ProjectItem>("/projects", payload, {
      headers: authHeaders(),
    });
    return data;
  },

  async updateProject(
    projectId: string,
    payload: { name?: string; description?: string; status?: "active" | "archived"; summary?: string }
  ): Promise<ProjectItem> {
    const { data } = await apiClient.patch<ProjectItem>(
      `/projects/${encodeURIComponent(projectId)}`,
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async deleteProject(projectId: string): Promise<void> {
    await apiClient.delete(`/projects/${encodeURIComponent(projectId)}`, {
      headers: authHeaders(),
    });
  },

  async getProjectWorkspace(projectId: string): Promise<ProjectWorkspaceBundle> {
    const { data } = await apiClient.get<ProjectWorkspaceBundle>(
      `/projects/${encodeURIComponent(projectId)}/workspace`,
      { headers: authHeaders() }
    );
    return data;
  },

  async inviteProjectMember(
    projectId: string,
    userId: string,
    role: "editor" | "viewer"
  ): Promise<void> {
    await apiClient.post(
      `/projects/${encodeURIComponent(projectId)}/members`,
      { user_id: userId, role },
      { headers: authHeaders() }
    );
  },

  async addProjectComment(
    projectId: string,
    content: string,
    taskRef?: string
  ): Promise<void> {
    await apiClient.post(
      `/projects/${encodeURIComponent(projectId)}/comments`,
      { content, task_ref: taskRef },
      { headers: authHeaders() }
    );
  },

  async listNotifications(unreadOnly = false): Promise<NotificationItem[]> {
    const { data } = await apiClient.get<NotificationItem[]>("/notifications", {
      params: { unread_only: unreadOnly },
      headers: authHeaders(),
    });
    return data;
  },

  async markNotificationRead(notificationId: string, isRead = true): Promise<NotificationItem> {
    const { data } = await apiClient.patch<NotificationItem>(
      `/notifications/${encodeURIComponent(notificationId)}`,
      { is_read: isRead },
      { headers: authHeaders() }
    );
    return data;
  },

  async markAllNotificationsRead(): Promise<void> {
    await apiClient.post("/notifications/read-all", {}, { headers: authHeaders() });
  },

  async search(q: string, category?: string, limit = 20, offset = 0): Promise<SearchResponse> {
    const { data } = await apiClient.get<SearchResponse>("/search", {
      params: { q, category: category || undefined, limit, offset },
      headers: authHeaders(),
    });
    return data;
  },

  async getAnalyticsOverview(filters?: {
    project_id?: string;
    agent_slug?: string;
    date_from?: string;
    date_to?: string;
  }): Promise<AnalyticsOverview> {
    const { data } = await apiClient.get<AnalyticsOverview>("/analytics/overview", {
      params: filters,
      headers: authHeaders(),
    });
    return data;
  },

  async listOrganizations(): Promise<OrganizationItem[]> {
    const { data } = await apiClient.get<OrganizationItem[]>("/organizations", {
      headers: authHeaders(),
    });
    return data;
  },

  async createOrganization(payload: {
    name: string;
    slug: string;
    description: string;
  }): Promise<OrganizationItem> {
    const { data } = await apiClient.post<OrganizationItem>("/organizations", payload, {
      headers: authHeaders(),
    });
    return data;
  },

  async listAdminUsers(): Promise<PlatformUser[]> {
    const { data } = await apiClient.get<PlatformUser[]>("/admin/users", {
      headers: authHeaders(),
    });
    return data;
  },

  async updateAdminUserRole(userId: string, role: string): Promise<void> {
    await apiClient.patch(
      `/admin/users/${encodeURIComponent(userId)}/role`,
      { role },
      { headers: authHeaders() }
    );
  },

  async getAdminAuditLogs(): Promise<Array<Record<string, unknown>>> {
    const { data } = await apiClient.get<Array<Record<string, unknown>>>("/admin/audit-logs", {
      headers: authHeaders(),
    });
    return data;
  },

  async listConversations(): Promise<ConversationItem[]> {
    const { data } = await apiClient.get<ConversationItem[]>("/conversations", {
      headers: authHeaders(),
    });
    return data;
  },

  async getConversation(conversationId: string): Promise<ConversationItem> {
    const { data } = await apiClient.get<ConversationItem>(
      `/conversations/${encodeURIComponent(conversationId)}`,
      { headers: authHeaders() }
    );
    return data;
  },

  async createConversation(title: string, projectKey?: string | null): Promise<ConversationItem> {
    const { data } = await apiClient.post<ConversationItem>(
      "/conversations",
      { title, project_key: projectKey || undefined },
      { headers: authHeaders() }
    );
    return data;
  },

  async appendConversationMessage(
    conversationId: string,
    role: "user" | "assistant",
    content: string
  ): Promise<void> {
    await apiClient.post(
      `/conversations/${encodeURIComponent(conversationId)}/messages`,
      { role, content },
      { headers: authHeaders() }
    );
  },

  async archiveConversation(conversationId: string, status: "active" | "archived"): Promise<void> {
    await apiClient.patch(
      `/conversations/${encodeURIComponent(conversationId)}`,
      { status },
      { headers: authHeaders() }
    );
  },

  async deleteConversation(conversationId: string): Promise<void> {
    await apiClient.delete(`/conversations/${encodeURIComponent(conversationId)}`, {
      headers: authHeaders(),
    });
  },

  async logout(): Promise<void> {
    const token = getStoredAccessToken();
    if (!token) return;
    await apiClient.post(
      "/auth/logout",
      {},
      { headers: { Authorization: `Bearer ${token}` } }
    );
  },

  async exportMyData(): Promise<Record<string, unknown>> {
    const { data } = await apiClient.get<Record<string, unknown>>("/users/me/export", {
      headers: authHeaders(),
    });
    return data;
  },

  async deleteMyAccount(): Promise<{ deleted: boolean }> {
    const { data } = await apiClient.delete<{ deleted: boolean }>("/users/me", {
      headers: authHeaders(),
    });
    setStoredAccessToken(null);
    return data;
  },

  async getAdminMetrics(): Promise<{
    collected_since: string;
    active_requests: number;
    total_requests: number;
    errors_4xx: number;
    errors_5xx: number;
    error_rate_pct: number;
    server_error_rate_pct: number;
    latency_ms: { avg: number; p95: number; p99: number };
    top_routes: Array<{
      route: string;
      requests: number;
      errors_4xx: number;
      errors_5xx: number;
      avg_latency_ms: number;
      max_latency_ms: number;
    }>;
  }> {
    const { data } = await apiClient.get("/admin/metrics", {
      headers: authHeaders(),
    });
    return data;
  },
};
