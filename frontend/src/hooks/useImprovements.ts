import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { improvementService } from "@/services/improvementService";
import { getStoredAccessToken } from "@/services/modelService";
import type { AutonomySettings } from "@/types/improvements";

export function usePerformanceSummary(enabled = true) {
  return useQuery({
    queryKey: ["phase7", "performance"],
    queryFn: () => improvementService.getPerformanceSummary(),
    enabled: enabled && Boolean(getStoredAccessToken()),
    refetchInterval: 8000,
  });
}

export function useImprovementsList(enabled = true) {
  return useQuery({
    queryKey: ["phase7", "improvements"],
    queryFn: () => improvementService.listImprovements(),
    enabled: enabled && Boolean(getStoredAccessToken()),
  });
}

export function useEvaluationsList(enabled = true, taskId?: string) {
  return useQuery({
    queryKey: ["phase7", "evaluations", taskId ?? "all"],
    queryFn: () => improvementService.listEvaluations(taskId),
    enabled: enabled && Boolean(getStoredAccessToken()),
  });
}

export function useAutonomySettings(enabled = true) {
  return useQuery({
    queryKey: ["phase7", "autonomy"],
    queryFn: () => improvementService.getAutonomySettings(),
    enabled: enabled && Boolean(getStoredAccessToken()),
  });
}

export function useImprovementMutations() {
  const qc = useQueryClient();
  const invalidateAll = () => qc.invalidateQueries({ queryKey: ["phase7"] });

  const analyze = useMutation({
    mutationFn: () => improvementService.analyzeAndPropose(),
    onSuccess: invalidateAll,
  });

  const validate = useMutation({
    mutationFn: (changeId: string) => improvementService.validateProposal(changeId),
    onSuccess: invalidateAll,
  });

  const approve = useMutation({
    mutationFn: ({ changeId, comment }: { changeId: string; comment?: string }) =>
      improvementService.approveProposal(changeId, comment),
    onSuccess: invalidateAll,
  });

  const reject = useMutation({
    mutationFn: ({ changeId, comment }: { changeId: string; comment?: string }) =>
      improvementService.rejectProposal(changeId, comment),
    onSuccess: invalidateAll,
  });

  const deploy = useMutation({
    mutationFn: ({ changeId, comment }: { changeId: string; comment?: string }) =>
      improvementService.deployChange(changeId, comment),
    onSuccess: invalidateAll,
  });

  const rollback = useMutation({
    mutationFn: ({ changeId, comment }: { changeId: string; comment?: string }) =>
      improvementService.rollbackChange(changeId, comment),
    onSuccess: invalidateAll,
  });

  const updateAutonomy = useMutation({
    mutationFn: (payload: Partial<AutonomySettings>) =>
      improvementService.updateAutonomySettings(payload),
    onSuccess: invalidateAll,
  });

  return {
    analyze,
    validate,
    approve,
    reject,
    deploy,
    rollback,
    updateAutonomy,
  };
}
