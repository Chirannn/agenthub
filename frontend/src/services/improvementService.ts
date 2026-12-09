import { apiClient } from "@/services/apiClient";
import { getStoredAccessToken } from "@/services/modelService";
import type {
  AutonomySettings,
  ImprovementProposalItem,
  PerformanceSummary,
} from "@/types/improvements";
import type { TaskEvaluationItem } from "@/types/tasks";

function authHeaders() {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export const improvementService = {
  async getPerformanceSummary(): Promise<PerformanceSummary> {
    const { data } = await apiClient.get<PerformanceSummary>("/performance/summary", {
      headers: authHeaders(),
    });
    return data;
  },

  async listEvaluations(taskId?: string): Promise<TaskEvaluationItem[]> {
    const { data } = await apiClient.get<TaskEvaluationItem[]>("/evaluations", {
      params: taskId ? { task_id: taskId } : undefined,
      headers: authHeaders(),
    });
    return data;
  },

  async listImprovements(): Promise<ImprovementProposalItem[]> {
    const { data } = await apiClient.get<ImprovementProposalItem[]>("/improvements", {
      headers: authHeaders(),
    });
    return data;
  },

  async analyzeAndPropose(): Promise<ImprovementProposalItem[]> {
    const { data } = await apiClient.post<ImprovementProposalItem[]>(
      "/improvements/analyze",
      {},
      { headers: authHeaders() }
    );
    return data;
  },

  async validateProposal(changeId: string): Promise<ImprovementProposalItem> {
    const { data } = await apiClient.post<ImprovementProposalItem>(
      `/improvements/${encodeURIComponent(changeId)}/validate`,
      {},
      { headers: authHeaders() }
    );
    return data;
  },

  async approveProposal(changeId: string, comment?: string): Promise<ImprovementProposalItem> {
    const { data } = await apiClient.post<ImprovementProposalItem>(
      `/improvements/${encodeURIComponent(changeId)}/approve`,
      { comment },
      { headers: authHeaders() }
    );
    return data;
  },

  async rejectProposal(changeId: string, comment?: string): Promise<ImprovementProposalItem> {
    const { data } = await apiClient.post<ImprovementProposalItem>(
      `/improvements/${encodeURIComponent(changeId)}/reject`,
      { comment },
      { headers: authHeaders() }
    );
    return data;
  },

  async deployChange(changeId: string, comment?: string): Promise<ImprovementProposalItem> {
    const { data } = await apiClient.post<ImprovementProposalItem>(
      `/changes/${encodeURIComponent(changeId)}/deploy`,
      { comment },
      { headers: authHeaders() }
    );
    return data;
  },

  async rollbackChange(changeId: string, comment?: string): Promise<ImprovementProposalItem> {
    const { data } = await apiClient.post<ImprovementProposalItem>(
      `/changes/${encodeURIComponent(changeId)}/rollback`,
      { comment },
      { headers: authHeaders() }
    );
    return data;
  },

  async getAutonomySettings(): Promise<AutonomySettings> {
    const { data } = await apiClient.get<AutonomySettings>("/autonomy/settings", {
      headers: authHeaders(),
    });
    return data;
  },

  async updateAutonomySettings(
    payload: Partial<AutonomySettings>
  ): Promise<AutonomySettings> {
    const { data } = await apiClient.patch<AutonomySettings>(
      "/autonomy/settings",
      payload,
      { headers: authHeaders() }
    );
    return data;
  },
};
