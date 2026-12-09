import { apiClient } from "@/services/apiClient";
import { getStoredAccessToken } from "@/services/modelService";
import type {
  ApprovalDecisionPayload,
  TaskCreatePayload,
  TaskSummary,
  WorkflowDetail,
  WorkflowEventItem,
} from "@/types/tasks";
import { env } from "@/utils/env";

function authHeaders() {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export const taskService = {
  async createTask(payload: TaskCreatePayload): Promise<TaskSummary> {
    const { data } = await apiClient.post<TaskSummary>("/tasks", payload, {
      headers: authHeaders(),
    });
    return data;
  },

  async listTasks(): Promise<TaskSummary[]> {
    const { data } = await apiClient.get<TaskSummary[]>("/tasks", {
      headers: authHeaders(),
    });
    return data;
  },

  async getWorkflow(taskId: string): Promise<WorkflowDetail> {
    const { data } = await apiClient.get<WorkflowDetail>(
      `/tasks/${taskId}/workflow`,
      { headers: authHeaders() }
    );
    return data;
  },

  async pauseTask(taskId: string): Promise<TaskSummary> {
    const { data } = await apiClient.post<TaskSummary>(
      `/tasks/${taskId}/pause`,
      null,
      { headers: authHeaders() }
    );
    return data;
  },

  async resumeTask(taskId: string): Promise<TaskSummary> {
    const { data } = await apiClient.post<TaskSummary>(
      `/tasks/${taskId}/resume`,
      null,
      { headers: authHeaders() }
    );
    return data;
  },

  async cancelTask(taskId: string): Promise<TaskSummary> {
    const { data } = await apiClient.post<TaskSummary>(
      `/tasks/${taskId}/cancel`,
      null,
      { headers: authHeaders() }
    );
    return data;
  },

  async submitApproval(
    taskId: string,
    payload: ApprovalDecisionPayload
  ): Promise<TaskSummary> {
    const { data } = await apiClient.post<TaskSummary>(
      `/tasks/${taskId}/approval`,
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async subscribeEvents(
    taskId: string,
    onEvent: (evt: WorkflowEventItem) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const token = getStoredAccessToken();
    const resp = await fetch(`${env.apiBaseUrl}/tasks/${taskId}/events`, {
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      signal,
    });
    if (!resp.ok || !resp.body) return;

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const dataLine = block.split("\n").find((l) => l.startsWith("data:"));
        if (!dataLine) continue;
        try {
          const evt = JSON.parse(dataLine.slice(5).trim()) as WorkflowEventItem;
          onEvent(evt);
        } catch {
          // Ignore parse glitches
        }
      }
    }
  },
};
