import { apiClient } from "@/services/apiClient";
import type {
  AvailableModel,
  ModelProviderHealth,
  ModelRoutingConfig,
  StreamEventFrame,
  StreamRequestPayload,
  UpdateModelConfigPayload,
  UpdateModelConfigResponse,
  UsageSummaryResponse,
} from "@/types/models";
import { env } from "@/utils/env";

const AUTH_TOKEN_STORAGE_KEY = "agenthub_access_token";
const REFRESH_TOKEN_STORAGE_KEY = "agenthub_refresh_token";

export function getStoredAccessToken(): string | null {
  return window.sessionStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
}

export function setStoredAccessToken(token: string | null): void {
  if (token) {
    window.sessionStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
  } else {
    window.sessionStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
  }
}

export function getStoredRefreshToken(): string | null {
  return window.sessionStorage.getItem(REFRESH_TOKEN_STORAGE_KEY);
}

export function setStoredRefreshToken(token: string | null): void {
  if (token) {
    window.sessionStorage.setItem(REFRESH_TOKEN_STORAGE_KEY, token);
  } else {
    window.sessionStorage.removeItem(REFRESH_TOKEN_STORAGE_KEY);
  }
}

export const modelService = {
  async getProviders(): Promise<ModelProviderHealth[]> {
    const { data } = await apiClient.get<ModelProviderHealth[]>("/models/providers");
    return data;
  },

  async getAvailableModels(probe = false): Promise<AvailableModel[]> {
    const { data } = await apiClient.get<AvailableModel[]>("/models/available", {
      params: { probe },
    });
    return data;
  },

  async getHealth(): Promise<ModelProviderHealth[]> {
    const { data } = await apiClient.get<ModelProviderHealth[]>("/models/health");
    return data;
  },

  async checkHealth(provider?: string): Promise<ModelProviderHealth[]> {
    const { data } = await apiClient.post<ModelProviderHealth[]>(
      "/models/health/check",
      null,
      { params: provider ? { provider } : undefined }
    );
    return data;
  },

  async getUsage(limit = 50): Promise<UsageSummaryResponse> {
    const { data } = await apiClient.get<UsageSummaryResponse>("/models/usage", {
      params: { limit },
    });
    return data;
  },

  async getConfig(): Promise<ModelRoutingConfig> {
    const { data } = await apiClient.get<ModelRoutingConfig>("/models/config");
    return data;
  },

  async updateConfig(
    payload: UpdateModelConfigPayload
  ): Promise<UpdateModelConfigResponse> {
    const token = getStoredAccessToken();
    const { data } = await apiClient.put<UpdateModelConfigResponse>(
      "/models/config",
      payload,
      {
        headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      }
    );
    return data;
  },

  async loginForConfig(email: string, password: string): Promise<string> {
    const { data } = await apiClient.post<{ access_token: string }>("/auth/login", {
      email,
      password,
    });
    setStoredAccessToken(data.access_token);
    return data.access_token;
  },

  async streamCompletion(
    payload: StreamRequestPayload,
    onEvent: (frame: StreamEventFrame) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const token = getStoredAccessToken();
    const response = await fetch(`${env.apiBaseUrl}/models/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
      signal,
    });

    if (!response.ok || !response.body) {
      let detail = `Stream request failed with HTTP ${response.status}`;
      try {
        const errJson = (await response.json()) as { error?: { message?: string }; detail?: string };
        detail = errJson.error?.message || errJson.detail || detail;
      } catch {
        // Ignore non-JSON error body
      }
      throw new Error(detail);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const parts = buffer.split("\n\n");
      buffer = parts.pop() ?? "";

      for (const block of parts) {
        const lines = block.split("\n");
        const dataLine = lines.find((l) => l.startsWith("data:"));
        if (!dataLine) continue;
        const rawJson = dataLine.slice(5).trim();
        if (!rawJson) continue;
        try {
          const parsed = JSON.parse(rawJson) as StreamEventFrame;
          onEvent(parsed);
        } catch {
          // Ignore malformed SSE line
        }
      }
    }
  },
};
