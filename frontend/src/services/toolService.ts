import { apiClient } from "@/services/apiClient";
import { getStoredAccessToken } from "@/services/modelService";
import type {
  IntegrationConnectionInfo,
  MCPServerDescriptor,
  ToolApprovalItem,
  ToolCategorySummary,
  ToolDescriptor,
  ToolExecutionHistoryItem,
  ToolExecutionResult,
} from "@/types/tools";

function authHeaders() {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export const toolService = {
  async listTools(category?: string): Promise<ToolDescriptor[]> {
    const { data } = await apiClient.get<ToolDescriptor[]>("/tools", {
      params: category ? { category } : undefined,
    });
    return data;
  },

  async listCategories(): Promise<ToolCategorySummary[]> {
    const { data } = await apiClient.get<ToolCategorySummary[]>("/tools/categories");
    return data;
  },

  async toggleTool(toolName: string, isEnabled: boolean): Promise<ToolDescriptor> {
    const { data } = await apiClient.post<ToolDescriptor>(
      `/tools/${encodeURIComponent(toolName)}/toggle`,
      { is_enabled: isEnabled },
      { headers: authHeaders() }
    );
    return data;
  },

  async executeTool(payload: {
    tool_name: string;
    arguments: Record<string, unknown>;
    approved?: boolean;
    approval_id?: string;
    idempotency_key?: string;
  }): Promise<ToolExecutionResult> {
    const { data } = await apiClient.post<ToolExecutionResult>("/tools/execute", payload, {
      headers: authHeaders(),
    });
    return data;
  },

  async listExecutions(limit = 30): Promise<ToolExecutionHistoryItem[]> {
    const { data } = await apiClient.get<ToolExecutionHistoryItem[]>("/tools/executions", {
      params: { limit },
      headers: authHeaders(),
    });
    return data;
  },

  async listApprovals(statusFilter?: string): Promise<ToolApprovalItem[]> {
    const { data } = await apiClient.get<ToolApprovalItem[]>("/tools/approvals", {
      params: statusFilter ? { status: statusFilter } : undefined,
      headers: authHeaders(),
    });
    return data;
  },

  async decideApproval(
    approvalId: string,
    decision: "approved" | "rejected",
    comment?: string
  ): Promise<ToolApprovalItem> {
    const { data } = await apiClient.post<ToolApprovalItem>(
      `/tools/approvals/${encodeURIComponent(approvalId)}/decision`,
      { decision, comment },
      { headers: authHeaders() }
    );
    return data;
  },

  async listIntegrations(): Promise<IntegrationConnectionInfo[]> {
    const { data } = await apiClient.get<IntegrationConnectionInfo[]>("/integrations", {
      headers: authHeaders(),
    });
    return data;
  },

  async connectIntegration(
    integrationName: string,
    payload: {
      auth_type: "oauth2" | "api_key";
      token: string;
      account_label?: string;
      scopes?: string[];
    }
  ): Promise<IntegrationConnectionInfo> {
    const { data } = await apiClient.post<IntegrationConnectionInfo>(
      `/integrations/${encodeURIComponent(integrationName)}/connect`,
      payload,
      { headers: authHeaders() }
    );
    return data;
  },

  async disconnectIntegration(integrationName: string): Promise<IntegrationConnectionInfo> {
    const { data } = await apiClient.post<IntegrationConnectionInfo>(
      `/integrations/${encodeURIComponent(integrationName)}/disconnect`,
      {},
      { headers: authHeaders() }
    );
    return data;
  },

  async listMCPServers(): Promise<MCPServerDescriptor[]> {
    const { data } = await apiClient.get<MCPServerDescriptor[]>("/mcp/servers");
    return data;
  },

  async registerMCPServer(payload: {
    server_name: string;
    transport: "http" | "sse";
    endpoint_url: string;
    description?: string;
    auth_token?: string;
    requires_approval?: boolean;
  }): Promise<MCPServerDescriptor> {
    const { data } = await apiClient.post<MCPServerDescriptor>("/mcp/servers", payload, {
      headers: authHeaders(),
    });
    return data;
  },

  async discoverMCPServer(serverName: string): Promise<MCPServerDescriptor> {
    const { data } = await apiClient.post<MCPServerDescriptor>(
      `/mcp/servers/${encodeURIComponent(serverName)}/discover`,
      {},
      { headers: authHeaders() }
    );
    return data;
  },

  async checkMCPHealth(serverName: string): Promise<MCPServerDescriptor> {
    const { data } = await apiClient.post<MCPServerDescriptor>(
      `/mcp/servers/${encodeURIComponent(serverName)}/health`,
      {},
      { headers: authHeaders() }
    );
    return data;
  },

  async deleteMCPServer(serverName: string): Promise<void> {
    await apiClient.delete(`/mcp/servers/${encodeURIComponent(serverName)}`, {
      headers: authHeaders(),
    });
  },
};
