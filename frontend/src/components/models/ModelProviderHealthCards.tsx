import { Activity, Cloud, RefreshCw, ShieldAlert } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge, type BadgeTone } from "@/components/common/StatusBadge";
import type {
  ModelProviderHealth,
  ProviderDetailedHealth,
} from "@/types/models";

interface ModelProviderHealthCardsProps {
  providers: ModelProviderHealth[];
  onVerifyOne: (slug: string) => void;
  onVerifyAll: () => void;
  isChecking: boolean;
  checkingSlug?: string | null;
}

const HEALTH_LABEL_MAP: Record<
  ProviderDetailedHealth,
  { label: string; tone: BadgeTone }
> = {
  connected: { label: "Connected", tone: "success" },
  configured: { label: "Configured (Unverified)", tone: "info" },
  unconfigured: { label: "Not configured", tone: "neutral" },
  unavailable: { label: "Unavailable", tone: "error" },
  authentication_failed: { label: "Authentication failed", tone: "error" },
  rate_limited: { label: "Rate limited", tone: "warning" },
  error: { label: "Unavailable", tone: "error" },
};

export function ModelProviderHealthCards({
  providers,
  onVerifyOne,
  onVerifyAll,
  isChecking,
  checkingSlug,
}: ModelProviderHealthCardsProps) {
  return (
    <SectionCard
      title="Cloud AI Providers & Health Monitoring"
      subtitle="Live connectivity, configuration status, latency, and rate-limit tracking (API keys remain server-side)"
      actions={
        <button
          type="button"
          onClick={onVerifyAll}
          disabled={isChecking}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent-500 hover:bg-accent-400 text-white text-xs font-medium transition-colors disabled:opacity-50"
        >
          <Activity
            className={`w-3.5 h-3.5 ${isChecking && !checkingSlug ? "animate-spin" : ""}`}
          />
          Validate All Providers
        </button>
      }
    >
      {providers.length === 0 ? (
        <div className="p-4 rounded-lg bg-surface-850 border border-slate-800 text-xs text-slate-400">
          Connect the FastAPI backend to inspect Gemini and Groq health status.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {providers.map((provider) => {
            const badge = HEALTH_LABEL_MAP[provider.health] ?? {
              label: provider.health,
              tone: "neutral" as BadgeTone,
            };
            const isVerifyingThis = isChecking && checkingSlug === provider.slug;

            return (
              <div
                key={provider.slug}
                className="p-4 rounded-xl bg-surface-850 border border-slate-800/90 flex flex-col justify-between gap-4"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <div className="p-2 rounded-lg bg-cyan-500/10 border border-cyan-500/25 text-cyan-300">
                        <Cloud className="w-4 h-4" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="text-sm font-semibold text-white">
                            {provider.name}
                          </h3>
                          {provider.is_default && (
                            <span className="px-1.5 py-0.5 text-[10px] font-medium rounded bg-accent-500/20 text-accent-300 border border-accent-500/30">
                              DEFAULT
                            </span>
                          )}
                          {provider.is_fallback && (
                            <span className="px-1.5 py-0.5 text-[10px] font-medium rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                              FALLBACK
                            </span>
                          )}
                        </div>
                        <span className="text-[11px] font-mono text-slate-400">
                          slug: {provider.slug}
                        </span>
                      </div>
                    </div>
                    <StatusBadge
                      tone={badge.tone}
                      label={badge.label}
                      pulse={provider.health === "connected"}
                    />
                  </div>

                  <p className="text-xs text-slate-400 mt-3 leading-relaxed">
                    {provider.detail}
                  </p>

                  {(provider.auth_failures > 0 || provider.rate_limit_hits > 0) && (
                    <div className="mt-2.5 p-2 rounded-lg bg-amber-500/10 border border-amber-500/25 text-[11px] text-amber-300 flex items-center gap-2">
                      <ShieldAlert className="w-3.5 h-3.5 shrink-0" />
                      <span>
                        Auth failures: {provider.auth_failures} · Rate limits:{" "}
                        {provider.rate_limit_hits}
                      </span>
                    </div>
                  )}

                  <div className="mt-3 pt-3 border-t border-slate-800/80 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                    <div>
                      <span className="text-slate-500 block">Credentials</span>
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
                        {provider.latency_ms !== null
                          ? `${provider.latency_ms}ms`
                          : "—"}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Last Success</span>
                      <span className="text-slate-200 font-mono truncate block">
                        {provider.last_success_at
                          ? new Date(provider.last_success_at).toLocaleTimeString()
                          : "Never"}
                      </span>
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => onVerifyOne(provider.slug)}
                  disabled={isChecking}
                  className="inline-flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-surface-800 hover:bg-surface-700 border border-slate-700 text-xs font-medium text-slate-200 transition-colors disabled:opacity-50"
                >
                  <RefreshCw
                    className={`w-3.5 h-3.5 ${isVerifyingThis ? "animate-spin" : ""}`}
                  />
                  {isVerifyingThis ? "Validating..." : `Verify ${provider.name}`}
                </button>
              </div>
            );
          })}
        </div>
      )}
    </SectionCard>
  );
}
