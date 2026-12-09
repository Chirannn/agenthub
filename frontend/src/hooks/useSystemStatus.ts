import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { systemService } from "@/services/systemService";

export function useHealthStatus() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => systemService.getHealth(),
    refetchInterval: 15000,
    staleTime: 5000,
    refetchOnWindowFocus: false,
    retry: 1,
  });
}

export function useRuntimeHealth() {
  return useQuery({
    queryKey: ["health", "runtime"],
    queryFn: () => systemService.getRuntimeHealth(),
    refetchInterval: 15000,
    staleTime: 5000,
    refetchOnWindowFocus: false,
    retry: 1,
  });
}

export function useSystemStatus(probeProviders = false) {
  return useQuery({
    queryKey: ["system-status", probeProviders],
    queryFn: () => systemService.getSystemStatus(probeProviders),
    refetchInterval: 15000,
    staleTime: 5000,
    refetchOnWindowFocus: false,
    retry: 1,
  });
}

export function useVerifyProvider() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (slug: string) => systemService.verifyProvider(slug),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["system-status"] });
    },
  });
}
