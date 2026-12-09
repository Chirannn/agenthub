import { apiClient } from "@/services/apiClient";
import { getStoredAccessToken } from "@/services/modelService";
import type {
  AgentCapabilities,
  AgentCommunicationLogItem,
  AgentConfigUpdatePayload,
  AgentExecutionRequest,
  AgentExecutionResult,
  AgentSummary,
} from "@/types/agents";

function authHeaders() {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export const agentService = {
  async listAgents(): Promise<AgentSummary[]> {
    const { data } = await apiClient.get<AgentSummary[]>("/agents");
    return data;
  },

  async getAgent(agentId: string): Promise<AgentSummary> {
    const { data } = await apiClient.get<AgentSummary>(`/agents/${agentId}`);
    return data;
  },

  async getCapabilities(agentId: string): Promise<AgentCapabilities> {
    const { data } = await apiClient.get<AgentCapabilities>(
      `/agents/${agentId}/capabilities`
    );
    return data;
  },

  async updateConfig(
    agentId: string,
    payload: AgentConfigUpdatePayload
  ): Promise<AgentSummary> {
    const { data } = await apiClient.put<AgentSummary>(
      `/agents/${agentId}/config`,
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async executeAgent(
    agentId: string,
    body: AgentExecutionRequest
  ): Promise<AgentExecutionResult> {
    const { data } = await apiClient.post<AgentExecutionResult>(
      `/agents/${agentId}/execute`,
      body,
      { headers: authHeaders() }
    );
    return data;
  },

  async getExecutionLogs(
    agentSlug?: string,
    limit = 50
  ): Promise<AgentExecutionResult[]> {
    const { data } = await apiClient.get<AgentExecutionResult[]>(
      "/agents/logs/executions",
      {
        params: { ...(agentSlug ? { agent_slug: agentSlug } : {}), limit },
        headers: authHeaders(),
      }
    );
    return data;
  },

  async getCommunicationLogs(
    agentSlug?: string,
    limit = 50
  ): Promise<AgentCommunicationLogItem[]> {
    const { data } = await apiClient.get<AgentCommunicationLogItem[]>(
      "/agents/logs/communications",
      {
        params: { ...(agentSlug ? { agent_slug: agentSlug } : {}), limit },
        headers: authHeaders(),
      }
    );
    return data;
  },
};
