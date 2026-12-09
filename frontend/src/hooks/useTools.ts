import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getStoredAccessToken } from "@/services/modelService";
import { toolService } from "@/services/toolService";

export function useToolsList(category?: string) {
  return useQuery({
    queryKey: ["tools", "list", category ?? "all"],
    queryFn: () => toolService.listTools(category),
  });
}

export function useToolCategories() {
  return useQuery({
    queryKey: ["tools", "categories"],
    queryFn: () => toolService.listCategories(),
  });
}

export function useToolExecutions(enabled = true) {
  return useQuery({
    queryKey: ["tools", "executions"],
    queryFn: () => toolService.listExecutions(),
    enabled: enabled && Boolean(getStoredAccessToken()),
  });
}

export function useToolApprovals(enabled = true) {
  return useQuery({
    queryKey: ["tools", "approvals"],
    queryFn: () => toolService.listApprovals(),
    enabled: enabled && Boolean(getStoredAccessToken()),
  });
}

export function useIntegrationsList() {
  return useQuery({
    queryKey: ["tools", "integrations"],
    queryFn: () => toolService.listIntegrations(),
  });
}

export function useMCPServersList() {
  return useQuery({
    queryKey: ["tools", "mcp"],
    queryFn: () => toolService.listMCPServers(),
  });
}

export function useToolMutations() {
  const qc = useQueryClient();
  const invalidateAll = () => qc.invalidateQueries({ queryKey: ["tools"] });

  const toggle = useMutation({
    mutationFn: ({ toolName, isEnabled }: { toolName: string; isEnabled: boolean }) =>
      toolService.toggleTool(toolName, isEnabled),
    onSuccess: invalidateAll,
  });

  const execute = useMutation({
    mutationFn: toolService.executeTool,
    onSuccess: invalidateAll,
    onError: invalidateAll,
  });

  const decideApproval = useMutation({
    mutationFn: ({
      approvalId,
      decision,
      comment,
    }: {
      approvalId: string;
      decision: "approved" | "rejected";
      comment?: string;
    }) => toolService.decideApproval(approvalId, decision, comment),
    onSuccess: invalidateAll,
  });

  const connectIntegration = useMutation({
    mutationFn: ({
      integrationName,
      auth_type,
      token,
      account_label,
    }: {
      integrationName: string;
      auth_type: "oauth2" | "api_key";
      token: string;
      account_label?: string;
    }) =>
      toolService.connectIntegration(integrationName, {
        auth_type,
        token,
        account_label,
      }),
    onSuccess: invalidateAll,
  });

  const disconnectIntegration = useMutation({
    mutationFn: (integrationName: string) =>
      toolService.disconnectIntegration(integrationName),
    onSuccess: invalidateAll,
  });

  const registerMCP = useMutation({
    mutationFn: toolService.registerMCPServer,
    onSuccess: invalidateAll,
  });

  const discoverMCP = useMutation({
    mutationFn: (serverName: string) => toolService.discoverMCPServer(serverName),
    onSuccess: invalidateAll,
  });

  const checkMCPHealth = useMutation({
    mutationFn: (serverName: string) => toolService.checkMCPHealth(serverName),
    onSuccess: invalidateAll,
  });

  const deleteMCP = useMutation({
    mutationFn: (serverName: string) => toolService.deleteMCPServer(serverName),
    onSuccess: invalidateAll,
  });

  return {
    toggle,
    execute,
    decideApproval,
    connectIntegration,
    disconnectIntegration,
    registerMCP,
    discoverMCP,
    checkMCPHealth,
    deleteMCP,
  };
}
