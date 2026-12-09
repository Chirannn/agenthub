import { apiClient } from "@/services/apiClient";
import { getStoredAccessToken } from "@/services/modelService";
import type {
  ConversationItem,
  ConversationSummary,
  MemoryCategory,
  MemoryItem,
  MemoryPreferences,
  MemorySearchResponse,
  MemoryStats,
  RetentionPolicy,
  RetentionStatus,
} from "@/types/memory";

function authHeaders() {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export const memoryService = {
  async getStats(): Promise<MemoryStats> {
    const { data } = await apiClient.get<MemoryStats>("/memory/stats", {
      headers: authHeaders(),
    });
    return data;
  },

  async listMemories(params?: {
    memory_type?: MemoryCategory;
    retention_status?: RetentionStatus;
    limit?: number;
  }): Promise<MemoryItem[]> {
    const { data } = await apiClient.get<MemoryItem[]>("/memory", {
      params,
      headers: authHeaders(),
    });
    return data;
  },

  async createMemory(payload: {
    content: string;
    memory_type?: MemoryCategory;
    project_key?: string;
    retention_policy?: RetentionPolicy;
    policy_approved?: boolean;
  }): Promise<MemoryItem> {
    const { data } = await apiClient.post<MemoryItem>("/memory", payload, {
      headers: authHeaders(),
    });
    return data;
  },

  async updateMemory(
    memoryId: string,
    payload: {
      content?: string;
      retention_status?: RetentionStatus;
      retention_policy?: RetentionPolicy;
    }
  ): Promise<MemoryItem> {
    const { data } = await apiClient.patch<MemoryItem>(
      `/memory/${memoryId}`,
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async deleteMemory(memoryId: string): Promise<void> {
    await apiClient.delete(`/memory/${memoryId}`, { headers: authHeaders() });
  },

  async searchMemories(payload: {
    query: string;
    mode?: "hybrid" | "semantic" | "keyword";
    memory_types?: MemoryCategory[];
    include_outdated?: boolean;
    limit?: number;
  }): Promise<MemorySearchResponse> {
    const { data } = await apiClient.post<MemorySearchResponse>(
      "/memory/search",
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async submitFeedback(payload: {
    memory_id: string;
    helpful?: boolean;
    mark_outdated?: boolean;
    correction_content?: string;
  }): Promise<MemoryItem> {
    const { data } = await apiClient.post<MemoryItem>(
      "/memory/feedback",
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async getPreferences(): Promise<MemoryPreferences> {
    const { data } = await apiClient.get<MemoryPreferences>(
      "/memory/preferences",
      { headers: authHeaders() }
    );
    return data;
  },

  async updatePreferences(
    payload: MemoryPreferences
  ): Promise<MemoryPreferences> {
    const { data } = await apiClient.put<MemoryPreferences>(
      "/memory/preferences",
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async listConversations(): Promise<ConversationItem[]> {
    const { data } = await apiClient.get<ConversationItem[]>("/conversations", {
      headers: authHeaders(),
    });
    return data;
  },

  async summarizeConversation(
    conversationId: string
  ): Promise<ConversationSummary> {
    const { data } = await apiClient.post<ConversationSummary>(
      `/conversations/${conversationId}/summarize`,
      null,
      { headers: authHeaders() }
    );
    return data;
  },
};
