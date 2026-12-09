import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getStoredAccessToken } from "@/services/modelService";
import { memoryService } from "@/services/memoryService";
import type {
  MemoryCategory,
  MemoryPreferences,
  RetentionPolicy,
  RetentionStatus,
} from "@/types/memory";

export function useMemoryStats(enabled = true) {
  return useQuery({
    queryKey: ["memory-stats"],
    queryFn: () => memoryService.getStats(),
    enabled: enabled && Boolean(getStoredAccessToken()),
    retry: 1,
  });
}

export function useMemoriesList(params?: {
  memory_type?: MemoryCategory;
  retention_status?: RetentionStatus;
}) {
  return useQuery({
    queryKey: ["memories-list", params?.memory_type, params?.retention_status],
    queryFn: () => memoryService.listMemories({ ...params, limit: 100 }),
    enabled: Boolean(getStoredAccessToken()),
    retry: 1,
  });
}

export function useMemoryPreferences() {
  return useQuery({
    queryKey: ["memory-preferences"],
    queryFn: () => memoryService.getPreferences(),
    enabled: Boolean(getStoredAccessToken()),
    retry: 1,
  });
}

export function useConversationsList() {
  return useQuery({
    queryKey: ["conversations-list"],
    queryFn: () => memoryService.listConversations(),
    enabled: Boolean(getStoredAccessToken()),
    retry: 1,
  });
}

export function useMemoryMutations() {
  const queryClient = useQueryClient();
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["memory-stats"] });
    void queryClient.invalidateQueries({ queryKey: ["memories-list"] });
    void queryClient.invalidateQueries({ queryKey: ["memory-preferences"] });
    void queryClient.invalidateQueries({ queryKey: ["conversations-list"] });
  };

  return {
    create: useMutation({
      mutationFn: (payload: {
        content: string;
        memory_type?: MemoryCategory;
        project_key?: string;
        retention_policy?: RetentionPolicy;
        policy_approved?: boolean;
      }) => memoryService.createMemory(payload),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({
        id,
        payload,
      }: {
        id: string;
        payload: {
          content?: string;
          retention_status?: RetentionStatus;
          retention_policy?: RetentionPolicy;
        };
      }) => memoryService.updateMemory(id, payload),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: string) => memoryService.deleteMemory(id),
      onSuccess: invalidate,
    }),
    search: useMutation({
      mutationFn: (payload: {
        query: string;
        mode?: "hybrid" | "semantic" | "keyword";
        memory_types?: MemoryCategory[];
        include_outdated?: boolean;
      }) => memoryService.searchMemories(payload),
    }),
    feedback: useMutation({
      mutationFn: (payload: {
        memory_id: string;
        helpful?: boolean;
        mark_outdated?: boolean;
        correction_content?: string;
      }) => memoryService.submitFeedback(payload),
      onSuccess: invalidate,
    }),
    updatePreferences: useMutation({
      mutationFn: (payload: MemoryPreferences) =>
        memoryService.updatePreferences(payload),
      onSuccess: invalidate,
    }),
    summarizeConversation: useMutation({
      mutationFn: (conversationId: string) =>
        memoryService.summarizeConversation(conversationId),
      onSuccess: invalidate,
    }),
  };
}
