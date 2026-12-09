import { apiClient } from "@/services/apiClient";
import type {
  AIProviderStatus,
  HealthResponse,
  LocalRuntimeHealth,
  SystemStatusResponse,
} from "@/types/system";

export const systemService = {
  async getHealth(): Promise<HealthResponse> {
    const { data } = await apiClient.get<HealthResponse>("/health");
    return data;
  },

  async getRuntimeHealth(): Promise<LocalRuntimeHealth> {
    const { data } = await apiClient.get<LocalRuntimeHealth>("/health/runtime");
    return data;
  },

  async getSystemStatus(probeProviders = false): Promise<SystemStatusResponse> {
    const { data } = await apiClient.get<SystemStatusResponse>("/system/status", {
      params: { probe_providers: probeProviders },
    });
    return data;
  },

  async verifyProvider(providerSlug: string): Promise<AIProviderStatus> {
    const { data } = await apiClient.post<AIProviderStatus>(
      `/providers/${providerSlug}/verify`
    );
    return data;
  },
};
