import { Cloud, RefreshCw } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge, type BadgeTone } from "@/components/common/StatusBadge";
import type { AIProviderStatus } from "@/types/system";

interface ProviderCardsProps {
  providers: AIProviderStatus[];
  onVerify?: (slug: string) => void;
  verifyingSlug?: string | null;
}

function mapHealthTone(health: AIProviderStatus["health"]): BadgeTone {
  switch (health) {
    case "connected":
      return "success";
    case "configured":
      return "info";
    case "rate_limited":
      return "warning";
    case "authentication_failed":
    case "unavailable":
    case "error":
      return "error";
    default:
      return "neutral";
  }
}

export function ProviderCards({
  providers,
  onVerify,
  verifyingSlug,
}: ProviderCardsProps) {
  return (
    <SectionCard
      title="Cloud AI Providers"
      subtitle="Server-side provider adapters (API keys are never exposed to the browser)"
    >
      {providers.length === 0 ? (
        <div className="p-4 rounded-lg bg-surface-850 border border-slate-800 text-xs text-slate-400">
          Connect the backend to inspect Cloud AI provider configuration status.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {providers.map((provider) => {
            const isVerifying = verifyingSlug === provider.slug;
            return (
              <div
                key={provider.slug}
                className="p-4 rounded-lg bg-surface-850 border border-slate-800/90 flex flex-col justify-between gap-4"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <div className="p-2 rounded-lg bg-cyan-500/10 border border-cyan-500/25 text-cyan-300">
                        <Cloud className="w-4 h-4" />
                      </div>
                      <div>
                        <h3 className="text-sm font-semibold text-white">
                          {provider.name}
                        </h3>
                        <span className="text-[11px] font-mono text-slate-400">
                          slug: {provider.slug}
                        </span>
                      </div>
                    </div>
                    <StatusBadge
                      tone={mapHealthTone(provider.health)}
                      label={provider.health}
                    />
                  </div>

                  <p className="text-xs text-slate-400 mt-3">{provider.detail}</p>

                  <div className="mt-3 pt-3 border-t border-slate-800/80 grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <span className="text-slate-500 block">API Key</span>
                      <span className="text-slate-200 font-medium">
                        {provider.configured ? "Configured" : "Not Set"}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Active Model</span>
                      <span className="text-slate-200 font-mono truncate block">
                        {provider.active_model || "Unset"}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Latency</span>
                      <span className="text-slate-200 font-mono">
                        {provider.latency_ms !== null && provider.latency_ms !== undefined
                          ? `${provider.latency_ms}ms`
                          : "—"}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Last Success</span>
                      <span className="text-slate-200 font-mono truncate block">
                        {provider.last_success_at
                          ? new Date(provider.last_success_at).toLocaleTimeString()
                          : "Pending"}
                      </span>
                    </div>
                  </div>
                </div>

                {onVerify && (
                  <button
                    type="button"
                    onClick={() => onVerify(provider.slug)}
                    disabled={isVerifying}
                    className="inline-flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-surface-800 hover:bg-surface-700 border border-slate-700 text-xs font-medium text-slate-200 transition-colors disabled:opacity-50"
                  >
                    <RefreshCw
                      className={`w-3.5 h-3.5 ${isVerifying ? "animate-spin" : ""}`}
                    />
                    {isVerifying ? "Verifying..." : "Verify Connection"}
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </SectionCard>
  );
}
