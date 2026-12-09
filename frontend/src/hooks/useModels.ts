import { useCallback, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { modelService } from "@/services/modelService";
import type {
  StreamEventFrame,
  StreamRequestPayload,
  UpdateModelConfigPayload,
} from "@/types/models";

export function useModelProviders() {
  return useQuery({
    queryKey: ["model-providers"],
    queryFn: () => modelService.getProviders(),
    refetchInterval: 30000,
    retry: 1,
  });
}

export function useAvailableModels(probe = false) {
  return useQuery({
    queryKey: ["available-models", probe],
    queryFn: () => modelService.getAvailableModels(probe),
    retry: 1,
  });
}

export function useModelConfig() {
  return useQuery({
    queryKey: ["model-config"],
    queryFn: () => modelService.getConfig(),
    retry: 1,
  });
}

export function useModelUsage(limit = 50) {
  return useQuery({
    queryKey: ["model-usage", limit],
    queryFn: () => modelService.getUsage(limit),
    refetchInterval: 20000,
    retry: 1,
  });
}

export function useCheckProviderHealth() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (provider?: string) => modelService.checkHealth(provider),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["model-providers"] });
      void queryClient.invalidateQueries({ queryKey: ["system-status"] });
    },
  });
}

export function useUpdateModelConfig() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: UpdateModelConfigPayload) =>
      modelService.updateConfig(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["model-config"] });
      void queryClient.invalidateQueries({ queryKey: ["model-providers"] });
      void queryClient.invalidateQueries({ queryKey: ["available-models"] });
    },
  });
}

export interface StreamState {
  isStreaming: boolean;
  output: string;
  activeProvider: string | null;
  activeModel: string | null;
  fallbackNotice: string | null;
  usage: StreamEventFrame["usage"] | null;
  latencyMs: number | null;
  error: string | null;
}

export function useModelStream() {
  const queryClient = useQueryClient();
  const abortRef = useRef<AbortController | null>(null);
  const [state, setState] = useState<StreamState>({
    isStreaming: false,
    output: "",
    activeProvider: null,
    activeModel: null,
    fallbackNotice: null,
    usage: null,
    latencyMs: null,
    error: null,
  });

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setState((prev) => ({
      ...prev,
      isStreaming: false,
    }));
  }, []);

  const start = useCallback(
    async (payload: StreamRequestPayload) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setState({
        isStreaming: true,
        output: "",
        activeProvider: payload.provider ?? null,
        activeModel: payload.model ?? null,
        fallbackNotice: null,
        usage: null,
        latencyMs: null,
        error: null,
      });

      try {
        await modelService.streamCompletion(
          payload,
          (frame) => {
            if (frame.event === "status") {
              setState((prev) => ({
                ...prev,
                activeProvider: frame.provider,
                activeModel: frame.model,
              }));
            } else if (frame.event === "fallback") {
              setState((prev) => ({
                ...prev,
                activeProvider: frame.provider,
                activeModel: frame.model,
                fallbackNotice: `Switched from ${frame.original_provider} to ${frame.provider}: ${frame.fallback_reason || "retryable failure"}`,
              }));
            } else if (frame.event === "delta" && frame.delta) {
              setState((prev) => ({
                ...prev,
                activeProvider: frame.provider,
                activeModel: frame.model,
                output: prev.output + frame.delta,
              }));
            } else if (frame.event === "done") {
              setState((prev) => ({
                ...prev,
                isStreaming: false,
                activeProvider: frame.provider,
                activeModel: frame.model,
                usage: frame.usage ?? null,
                latencyMs: frame.latency_ms ?? null,
              }));
            } else if (frame.event === "error") {
              setState((prev) => ({
                ...prev,
                isStreaming: false,
                error: frame.error || "Streaming failed.",
              }));
            }
          },
          controller.signal
        );
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setState((prev) => ({
            ...prev,
            isStreaming: false,
            error: err instanceof Error ? err.message : "Stream failed.",
          }));
        }
      } finally {
        abortRef.current = null;
        setState((prev) => ({ ...prev, isStreaming: false }));
        void queryClient.invalidateQueries({ queryKey: ["model-usage"] });
        void queryClient.invalidateQueries({ queryKey: ["model-providers"] });
      }
    },
    [queryClient]
  );

  return { state, start, cancel };
}
