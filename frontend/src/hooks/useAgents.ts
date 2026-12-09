import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { agentService } from "@/services/agentService";
import type {
  AgentConfigUpdatePayload,
  AgentExecutionRequest,
} from "@/types/agents";

export function useAgents() {
  return useQuery({
    queryKey: ["agents"],
    queryFn: () => agentService.listAgents(),
    refetchInterval: 20000,
    retry: 1,
  });
}

export function useAgentDetail(agentId: string) {
  return useQuery({
    queryKey: ["agent-detail", agentId],
    queryFn: () => agentService.getAgent(agentId),
    enabled: Boolean(agentId),
    retry: 1,
  });
}

export function useAgentCapabilities(agentId: string) {
  return useQuery({
    queryKey: ["agent-capabilities", agentId],
    queryFn: () => agentService.getCapabilities(agentId),
    enabled: Boolean(agentId),
    retry: 1,
  });
}

export function useAgentExecutionLogs(agentSlug?: string) {
  return useQuery({
    queryKey: ["agent-execution-logs", agentSlug ?? "all"],
    queryFn: () => agentService.getExecutionLogs(agentSlug, 50),
    refetchInterval: 15000,
    retry: 1,
  });
}

export function useAgentCommunicationLogs(agentSlug?: string) {
  return useQuery({
    queryKey: ["agent-comm-logs", agentSlug ?? "all"],
    queryFn: () => agentService.getCommunicationLogs(agentSlug, 50),
    refetchInterval: 15000,
    retry: 1,
  });
}

export function useUpdateAgentConfig(agentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: AgentConfigUpdatePayload) =>
      agentService.updateConfig(agentId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["agents"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-detail", agentId] });
    },
  });
}

export function useExecuteAgent(agentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AgentExecutionRequest) =>
      agentService.executeAgent(agentId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["agents"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-detail", agentId] });
      void queryClient.invalidateQueries({ queryKey: ["agent-execution-logs"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-comm-logs"] });
      void queryClient.invalidateQueries({ queryKey: ["model-usage"] });
    },
  });
}
