import { ArrowRightLeft, BarChart3, Inbox } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import type { UsageSummaryResponse } from "@/types/models";

interface UsageTelemetryPanelProps {
  usage?: UsageSummaryResponse;
  isLoading: boolean;
}

export function UsageTelemetryPanel({
  usage,
  isLoading,
}: UsageTelemetryPanelProps) {
  if (isLoading) {
    return (
      <SectionCard title="Token Usage & Request Telemetry">
        <div className="h-36 rounded-lg bg-surface-850 border border-slate-800 animate-pulse" />
      </SectionCard>
    );
  }

  const totals = usage?.totals;
  const recent = usage?.recent_requests ?? [];
  const fallbacks = usage?.fallback_history ?? [];

  return (
    <div className="space-y-6">
      <SectionCard
        title="Token Consumption & Request Telemetry"
        subtitle={`Source: ${usage?.source ?? "unavailable"} — real provider-reported counts only`}
        actions={
          <StatusBadge
            tone="info"
            label={`${totals?.requests ?? 0} Recorded Calls`}
            icon={<BarChart3 className="w-3 h-3" />}
          />
        }
      >
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-5">
          <div className="p-3.5 rounded-lg bg-surface-850 border border-slate-800">
            <span className="text-[11px] text-slate-400 block">
              Total Requests
            </span>
            <span className="text-lg font-semibold text-white font-mono">
              {totals?.requests ?? 0}
            </span>
            <span className="text-[11px] text-slate-500 block">
              {totals?.successful_requests ?? 0} ok / {totals?.failed_requests ?? 0} err
            </span>
          </div>
          <div className="p-3.5 rounded-lg bg-surface-850 border border-slate-800">
            <span className="text-[11px] text-slate-400 block">
              Input Tokens
            </span>
            <span className="text-lg font-semibold text-white font-mono">
              {totals?.prompt_tokens ?? 0}
            </span>
          </div>
          <div className="p-3.5 rounded-lg bg-surface-850 border border-slate-800">
            <span className="text-[11px] text-slate-400 block">
              Output Tokens
            </span>
            <span className="text-lg font-semibold text-white font-mono">
              {totals?.completion_tokens ?? 0}
            </span>
          </div>
          <div className="p-3.5 rounded-lg bg-surface-850 border border-slate-800">
            <span className="text-[11px] text-slate-400 block">
              Fallback Events
            </span>
            <span className="text-lg font-semibold text-amber-300 font-mono">
              {totals?.fallback_events ?? 0}
            </span>
          </div>
        </div>

        {recent.length === 0 ? (
          <div className="py-8 px-4 text-center rounded-lg border border-dashed border-slate-800 bg-surface-850/40">
            <Inbox className="w-7 h-7 text-slate-500 mx-auto mb-2" />
            <p className="text-xs font-medium text-slate-300">
              No AI model requests recorded yet
            </p>
            <p className="text-[11px] text-slate-500 mt-1">
              Execute a streaming or generation request to see verified token
              usage, request latency, and fallback events.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-3 font-medium">Provider</th>
                  <th className="py-2 pr-3 font-medium">Model</th>
                  <th className="py-2 pr-3 font-medium">Type</th>
                  <th className="py-2 pr-3 font-medium">Tokens</th>
                  <th className="py-2 pr-3 font-medium">Latency</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {recent.map((row) => (
                  <tr key={row.id} className="text-slate-300">
                    <td className="py-2 pr-3 font-mono">
                      {row.provider_slug}
                      {row.fallback_used && (
                        <span className="ml-1.5 text-[10px] text-amber-300">
                          (from {row.fallback_from_provider})
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-3 font-mono text-slate-200">
                      {row.model_identifier}
                    </td>
                    <td className="py-2 pr-3">{row.request_type}</td>
                    <td className="py-2 pr-3 font-mono">
                      {row.total_tokens} ({row.prompt_tokens}/{row.completion_tokens})
                    </td>
                    <td className="py-2 pr-3 font-mono">
                      {row.duration_ms !== null ? `${row.duration_ms}ms` : "—"}
                    </td>
                    <td className="py-2 pr-3">
                      <StatusBadge
                        tone={row.success ? "success" : "error"}
                        label={row.success ? "Success" : "Failed"}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="Fallback History"
        subtitle="Controlled provider switchovers triggered by retryable errors"
      >
        {fallbacks.length === 0 ? (
          <div className="text-xs text-slate-500 flex items-center gap-2 py-2">
            <ArrowRightLeft className="w-4 h-4" />
            <span>No provider fallback events recorded.</span>
          </div>
        ) : (
          <ul className="space-y-2 text-xs">
            {fallbacks.map((fb) => (
              <li
                key={fb.id}
                className="p-3 rounded-lg bg-surface-850 border border-amber-500/25 flex flex-wrap items-center justify-between gap-2"
              >
                <div>
                  <span className="font-mono text-amber-300">
                    {fb.fallback_from_provider} → {fb.provider_slug}
                  </span>
                  <span className="text-slate-400 ml-2">
                    ({fb.model_identifier})
                  </span>
                </div>
                <StatusBadge
                  tone={fb.success ? "success" : "error"}
                  label={fb.success ? "Recovered" : "Failed"}
                />
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
    </div>
  );
}
