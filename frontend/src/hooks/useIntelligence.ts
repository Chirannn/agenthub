import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { intelligenceService } from "@/services/intelligenceService";

export function useIntelligenceOverview(enabled: boolean) {
  return useQuery({
    queryKey: ["intelligence", "overview"],
    queryFn: () => intelligenceService.getOverview(),
    enabled,
    refetchInterval: enabled ? 20_000 : false,
  });
}

export function useIntelligenceDiagnostics(enabled: boolean) {
  return useQuery({
    queryKey: ["intelligence", "diagnostics"],
    queryFn: () => intelligenceService.getDiagnostics(),
    enabled,
  });
}

export function useHealingEvents(enabled: boolean) {
  return useQuery({
    queryKey: ["intelligence", "healing"],
    queryFn: () => intelligenceService.listHealingEvents(),
    enabled,
  });
}

export function useLearningInsights(enabled: boolean) {
  return useQuery({
    queryKey: ["intelligence", "learning"],
    queryFn: () => intelligenceService.getLearningInsights(),
    enabled,
  });
}

export function useOptimizationsList(enabled: boolean) {
  return useQuery({
    queryKey: ["intelligence", "optimizations"],
    queryFn: () => intelligenceService.listOptimizations(),
    enabled,
  });
}

export function useResourceIntelligence(enabled: boolean) {
  return useQuery({
    queryKey: ["intelligence", "resources"],
    queryFn: () => intelligenceService.getResourceIntelligence(),
    enabled,
  });
}

export function useIntelligenceMutations() {
  const qc = useQueryClient();
  const invalidateAll = () => {
    void qc.invalidateQueries({ queryKey: ["intelligence"] });
    void qc.invalidateQueries({ queryKey: ["improvements"] });
  };

  const triggerHeal = useMutation({
    mutationFn: intelligenceService.triggerHeal,
    onSuccess: invalidateAll,
  });

  const decideOptimization = useMutation({
    mutationFn: ({ id, approve }: { id: string; approve: boolean }) =>
      intelligenceService.decideOptimization(id, approve),
    onSuccess: invalidateAll,
  });

  const rollbackOptimization = useMutation({
    mutationFn: (id: string) => intelligenceService.rollbackOptimization(id),
    onSuccess: invalidateAll,
  });

  return {
    triggerHeal,
    decideOptimization,
    rollbackOptimization,
  };
}
