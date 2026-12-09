import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getStoredAccessToken } from "@/services/modelService";
import { platformService } from "@/services/platformService";
import type { UserPreferences } from "@/types/platform";

export function useCurrentUser(enabled = true) {
  return useQuery({
    queryKey: ["platform", "me"],
    queryFn: () => platformService.getMe(),
    enabled: enabled && Boolean(getStoredAccessToken()),
    retry: false,
  });
}

export function useUserPreferences(enabled = true) {
  return useQuery({
    queryKey: ["platform", "preferences"],
    queryFn: () => platformService.getPreferences(),
    enabled: enabled && Boolean(getStoredAccessToken()),
  });
}

export function useProjectsList(includeArchived = false) {
  return useQuery({
    queryKey: ["platform", "projects", includeArchived],
    queryFn: () => platformService.listProjects(includeArchived),
    enabled: Boolean(getStoredAccessToken()),
  });
}

export function useProjectWorkspace(projectId: string | null) {
  return useQuery({
    queryKey: ["platform", "project-workspace", projectId],
    queryFn: () => platformService.getProjectWorkspace(projectId!),
    enabled: Boolean(projectId) && Boolean(getStoredAccessToken()),
  });
}

export function useNotifications(unreadOnly = false) {
  return useQuery({
    queryKey: ["platform", "notifications", unreadOnly],
    queryFn: () => platformService.listNotifications(unreadOnly),
    enabled: Boolean(getStoredAccessToken()),
    refetchInterval: 8000,
  });
}

export function useAnalyticsOverview(filters?: {
  project_id?: string;
  agent_slug?: string;
  date_from?: string;
  date_to?: string;
}) {
  return useQuery({
    queryKey: ["platform", "analytics", filters ?? {}],
    queryFn: () => platformService.getAnalyticsOverview(filters),
    enabled: Boolean(getStoredAccessToken()),
  });
}

export function useConversationsList() {
  return useQuery({
    queryKey: ["platform", "conversations"],
    queryFn: () => platformService.listConversations(),
    enabled: Boolean(getStoredAccessToken()),
  });
}

export function useOrganizationsList() {
  return useQuery({
    queryKey: ["platform", "organizations"],
    queryFn: () => platformService.listOrganizations(),
    enabled: Boolean(getStoredAccessToken()),
  });
}

export function usePlatformMutations() {
  const qc = useQueryClient();
  const invalidate = () => qc.invalidateQueries({ queryKey: ["platform"] });

  const updatePreferences = useMutation({
    mutationFn: (payload: Partial<UserPreferences>) =>
      platformService.updatePreferences(payload),
    onSuccess: invalidate,
  });

  const confirmInferred = useMutation({
    mutationFn: ({ key, accept }: { key: string; accept: boolean }) =>
      platformService.confirmInferredPreference(key, accept),
    onSuccess: invalidate,
  });

  const createProject = useMutation({
    mutationFn: platformService.createProject,
    onSuccess: invalidate,
  });

  const updateProject = useMutation({
    mutationFn: ({
      projectId,
      payload,
    }: {
      projectId: string;
      payload: { name?: string; description?: string; status?: "active" | "archived"; summary?: string };
    }) => platformService.updateProject(projectId, payload),
    onSuccess: invalidate,
  });

  const deleteProject = useMutation({
    mutationFn: (projectId: string) => platformService.deleteProject(projectId),
    onSuccess: invalidate,
  });

  const markNotificationRead = useMutation({
    mutationFn: ({ id, isRead }: { id: string; isRead: boolean }) =>
      platformService.markNotificationRead(id, isRead),
    onSuccess: invalidate,
  });

  const markAllRead = useMutation({
    mutationFn: () => platformService.markAllNotificationsRead(),
    onSuccess: invalidate,
  });

  const createOrg = useMutation({
    mutationFn: platformService.createOrganization,
    onSuccess: invalidate,
  });

  return {
    updatePreferences,
    confirmInferred,
    createProject,
    updateProject,
    deleteProject,
    markNotificationRead,
    markAllRead,
    createOrg,
  };
}
