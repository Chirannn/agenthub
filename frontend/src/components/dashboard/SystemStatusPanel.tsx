import { memo } from "react";
import {
  Activity,
  CheckCircle2,
  Cpu,
  Database,
  Layers,
  Radio,
  Server,
  ShieldAlert,
  Wifi,
  XCircle,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import type { LocalRuntimeHealth, SystemStatusResponse } from "@/types/system";

interface SystemStatusPanelProps {
  data?: SystemStatusResponse;
  runtimeHealth?: LocalRuntimeHealth;
  isLoading: boolean;
  isError: boolean;
  errorMessage?: string;
}

function ServiceRow({
  name,
  available,
  tone,
  statusLabel,
  detail,
  subtext,
  latencyMs,
  icon: Icon,
}: {
  name: string;
  available: boolean;
  tone?: "success" | "warning" | "error";
  statusLabel: string;
  detail: string;
  subtext?: string | null;
  latencyMs?: number | null;
  icon: typeof Server;
}) {
  const effectiveTone = tone ?? (available ? "success" : "error");
  const boxColors =
    effectiveTone === "success"
      ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-400"
      : effectiveTone === "warning"
      ? "bg-amber-500/10 border-amber-500/30 text-amber-400"
      : "bg-rose-500/10 border-rose-500/30 text-rose-400";

  return (
    <div className="flex items-start justify-between gap-3 p-3.5 rounded-xl bg-surface-850/90 border border-slate-800/80">
      <div className="flex items-start gap-3 min-w-0">
        <div className={`p-2 rounded-lg border shrink-0 ${boxColors}`}>
          <Icon className="w-4 h-4" />
        </div>
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-white">{name}</span>
            {latencyMs !== null && latencyMs !== undefined && (
              <span className="text-[11px] font-mono text-slate-400">
                {latencyMs}ms
              </span>
            )}
          </div>
          <p className="text-xs text-slate-400 mt-0.5 break-words">{detail}</p>
          {subtext && (
            <p className="text-[11px] text-slate-500 mt-1 font-mono break-words">
              {subtext}
            </p>
          )}
        </div>
      </div>
      <StatusBadge
        tone={effectiveTone}
        label={statusLabel}
        icon={
          effectiveTone === "success" ? (
            <CheckCircle2 className="w-3 h-3" />
          ) : effectiveTone === "warning" ? (
            <ShieldAlert className="w-3 h-3" />
          ) : (
            <XCircle className="w-3 h-3" />
          )
        }
      />
    </div>
  );
}

export const SystemStatusPanel = memo(function SystemStatusPanel({
  data,
  runtimeHealth,
  isLoading,
  isError,
  errorMessage,
}: SystemStatusPanelProps) {
  if (isLoading) {
    return (
      <SectionCard
        title="System Connection Status"
        subtitle="Verifying backend, SQLite, local cache, task queue, event bus, and WebSocket readiness"
      >
        <div className="space-y-3">
          {[1, 2, 3, 4].map((item) => (
            <div
              key={item}
              className="h-16 rounded-xl bg-surface-850 border border-slate-800 animate-pulse"
            />
          ))}
        </div>
      </SectionCard>
    );
  }

  if (isError || !data) {
    return (
      <SectionCard
        title="System Connection Status"
        subtitle="Live local runtime check"
      >
        <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 flex items-start gap-3">
          <ShieldAlert className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
          <div>
            <div className="text-sm font-medium text-rose-200">
              Backend API unreachable
            </div>
            <p className="text-xs text-rose-300/80 mt-1">
              {errorMessage ||
                "Start the FastAPI backend to verify SQLite, local runtime, and Cloud AI provider status."}
            </p>
          </div>
        </div>
      </SectionCard>
    );
  }

  const { infrastructure } = data;
  const cache = runtimeHealth?.cache ?? infrastructure.cache;
  const queue = runtimeHealth?.queue ?? infrastructure.queue;
  const eventBus = runtimeHealth?.event_bus ?? infrastructure.event_bus;

  return (
    <SectionCard
      title="System Connection Status"
      subtitle={`Environment: ${data.application.environment} · v${data.application.version}`}
      actions={
        <StatusBadge
          tone={data.status === "operational" ? "success" : "warning"}
          label={data.status.toUpperCase()}
        />
      }
    >
      <div className="space-y-3">
        <ServiceRow
          name="Backend API"
          available={infrastructure.backend.available}
          statusLabel={infrastructure.backend.available ? "CONNECTED" : "OFFLINE"}
          detail={infrastructure.backend.detail}
          icon={Server}
        />

        <ServiceRow
          name="SQLite Database"
          available={infrastructure.database.available}
          statusLabel={infrastructure.database.available ? "CONNECTED" : "UNAVAILABLE"}
          detail={infrastructure.database.detail}
          subtext={`Journal: ${infrastructure.database.journal_mode ?? "WAL"} · Foreign Keys: ${
            infrastructure.database.foreign_keys_enabled ? "ON" : "OFF"
          } · Semantic Retrieval: ${
            infrastructure.database.local_semantic_retrieval ? "Local Cosine" : "Fallback"
          }`}
          latencyMs={infrastructure.database.latency_ms}
          icon={Database}
        />

        <ServiceRow
          name="Local Cache"
          available={cache.available}
          statusLabel={cache.status.toUpperCase()}
          detail={cache.detail}
          subtext={`Items: ${cache.size}/${cache.max_items} · Hit Rate: ${Math.round(
            cache.hit_rate * 100
          )}% · TTL: ${cache.default_ttl_seconds}s`}
          icon={Layers}
        />

        <ServiceRow
          name="Local Task Queue"
          available={queue.available}
          statusLabel={queue.status.toUpperCase()}
          detail={queue.detail}
          subtext={`Workers: ${queue.running_workers}/${queue.workers} · Queued: ${queue.queued_count} · Active: ${queue.active_count} · Durable: No (in-process)`}
          icon={Cpu}
        />

        <ServiceRow
          name="Event Bus"
          available={eventBus.available}
          statusLabel={eventBus.status.toUpperCase()}
          detail={eventBus.detail}
          subtext={`Channels: ${eventBus.channels} · Subscribers: ${eventBus.subscribers} · Published: ${eventBus.published_count}`}
          icon={Activity}
        />

        <ServiceRow
          name="WebSocket Monitor"
          available={infrastructure.websocket.available}
          statusLabel={infrastructure.websocket.available ? "READY" : "UNAVAILABLE"}
          detail={`${infrastructure.websocket.detail} (${infrastructure.websocket.endpoint})`}
          icon={infrastructure.websocket.available ? Wifi : Radio}
        />
      </div>
    </SectionCard>
  );
});
