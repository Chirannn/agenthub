import { useState } from "react";
import { ModelProviderHealthCards } from "@/components/models/ModelProviderHealthCards";
import { ModelRoutingPanel } from "@/components/models/ModelRoutingPanel";
import { StreamingPlaygroundCard } from "@/components/models/StreamingPlaygroundCard";
import { UsageTelemetryPanel } from "@/components/models/UsageTelemetryPanel";
import {
  useAvailableModels,
  useCheckProviderHealth,
  useModelConfig,
  useModelProviders,
  useModelStream,
  useModelUsage,
  useUpdateModelConfig,
} from "@/hooks/useModels";
import type { UpdateModelConfigPayload } from "@/types/models";

export function ModelsPage() {
  const [probeCatalog, setProbeCatalog] = useState(false);
  const [checkingSlug, setCheckingSlug] = useState<string | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const providersQuery = useModelProviders();
  const modelsQuery = useAvailableModels(probeCatalog);
  const configQuery = useModelConfig();
  const usageQuery = useModelUsage(50);
  const checkHealth = useCheckProviderHealth();
  const updateConfig = useUpdateModelConfig();
  const { state: streamState, start: startStream, cancel: cancelStream } =
    useModelStream();

  const handleVerifyOne = (slug: string) => {
    setCheckingSlug(slug);
    checkHealth.mutate(slug, {
      onSettled: () => setCheckingSlug(null),
    });
  };

  const handleVerifyAll = () => {
    setCheckingSlug(null);
    checkHealth.mutate(undefined);
  };

  const handleRefreshCatalog = () => {
    setProbeCatalog(true);
    void modelsQuery.refetch();
  };

  const handleSaveConfig = async (payload: UpdateModelConfigPayload) => {
    setSaveMessage(null);
    setSaveError(null);
    try {
      const res = await updateConfig.mutateAsync(payload);
      setSaveMessage(
        res.persisted
          ? "Configuration updated and persisted to PostgreSQL."
          : "Configuration updated in runtime (PostgreSQL unavailable for persistence)."
      );
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : "Failed to save configuration."
      );
    }
  };

  return (
    <div className="space-y-6">
      <ModelProviderHealthCards
        providers={providersQuery.data ?? []}
        onVerifyOne={handleVerifyOne}
        onVerifyAll={handleVerifyAll}
        isChecking={checkHealth.isPending}
        checkingSlug={checkingSlug}
      />

      <ModelRoutingPanel
        config={configQuery.data}
        availableModels={modelsQuery.data ?? []}
        onRefreshCatalog={handleRefreshCatalog}
        isProbingCatalog={modelsQuery.isFetching}
        onSaveConfig={handleSaveConfig}
        isSaving={updateConfig.isPending}
        saveStatusMessage={saveMessage}
        saveErrorMessage={saveError}
      />

      <StreamingPlaygroundCard
        streamState={streamState}
        defaultProvider={configQuery.data?.default_provider ?? "gemini"}
        onStartStream={startStream}
        onCancelStream={cancelStream}
      />

      <UsageTelemetryPanel
        usage={usageQuery.data}
        isLoading={usageQuery.isLoading}
      />

      {(modelsQuery.data ?? []).length > 0 && (
        <section className="rounded-xl border border-slate-800 bg-surface-900/70 p-4">
          <h3 className="text-sm font-semibold text-white mb-3">
            Model Capability Matrix
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Model</th>
                  <th className="py-2 pr-4">Provider</th>
                  <th className="py-2 pr-4">Vision</th>
                  <th className="py-2 pr-4">OCR</th>
                  <th className="py-2 pr-4">Audio</th>
                  <th className="py-2 pr-4">Context</th>
                  <th className="py-2 pr-4">Categories</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {(modelsQuery.data ?? []).map((m) => (
                  <tr key={`${m.provider}-${m.id}`}>
                    <td className="py-2 pr-4 font-medium text-white">{m.display_name || m.id}</td>
                    <td className="py-2 pr-4 uppercase text-slate-400">{m.provider}</td>
                    <td className="py-2 pr-4">{m.supports_vision ? "Yes" : "No"}</td>
                    <td className="py-2 pr-4">{m.supports_ocr ? "Yes" : "No"}</td>
                    <td className="py-2 pr-4">{m.supports_audio ? "Yes" : "No"}</td>
                    <td className="py-2 pr-4">
                      {m.context_window ? `${m.context_window.toLocaleString()} tok` : "—"}
                    </td>
                    <td className="py-2 pr-4 text-slate-400">
                      {(m.categories ?? ["text"]).join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
