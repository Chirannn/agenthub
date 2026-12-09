import { Radio, RefreshCw, Send } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge, type BadgeTone } from "@/components/common/StatusBadge";
import type { SocketState } from "@/hooks/useMonitorSocket";
import type { WebSocketMonitorEvent } from "@/types/system";

interface WebSocketMonitorCardProps {
  state: SocketState;
  events: WebSocketMonitorEvent[];
  onPing: () => void;
  onReconnect: () => void;
}

const SOCKET_TONES: Record<SocketState, BadgeTone> = {
  connected: "success",
  connecting: "info",
  disconnected: "neutral",
  error: "error",
};

export function WebSocketMonitorCard({
  state,
  events,
  onPing,
  onReconnect,
}: WebSocketMonitorCardProps) {
  return (
    <SectionCard
      title="WebSocket Execution Stream"
      subtitle="Live channel at /api/v1/ws/monitor prepared for real-time agent telemetry"
      actions={
        <div className="flex items-center gap-2">
          <StatusBadge
            tone={SOCKET_TONES[state]}
            label={`WS: ${state}`}
            pulse={state === "connected"}
          />
          {state === "connected" ? (
            <button
              type="button"
              onClick={onPing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-accent-500/20 hover:bg-accent-500/30 border border-accent-500/40 text-xs text-accent-300 font-medium transition-colors"
            >
              <Send className="w-3 h-3" />
              Send Ping
            </button>
          ) : (
            <button
              type="button"
              onClick={onReconnect}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 border border-slate-700 text-xs text-slate-200 font-medium transition-colors"
            >
              <RefreshCw className="w-3 h-3" />
              Reconnect
            </button>
          )}
        </div>
      }
    >
      <div className="rounded-lg bg-surface-950 border border-slate-800 p-3 font-mono text-xs space-y-2 max-h-64 overflow-y-auto">
        {events.length === 0 ? (
          <div className="flex items-center gap-2 text-slate-500 py-4 justify-center">
            <Radio className="w-4 h-4" />
            <span>Waiting for WebSocket telemetry frames...</span>
          </div>
        ) : (
          events.map((evt, idx) => (
            <div
              key={`${evt.timestamp}-${idx}`}
              className="border-b border-slate-800/60 pb-2 last:border-0 last:pb-0"
            >
              <span className="text-slate-500">
                [{new Date(evt.timestamp).toLocaleTimeString()}]
              </span>{" "}
              <span className="text-cyan-400">{evt.event}</span>{" "}
              {evt.data && (
                <span className="text-slate-300">
                  {JSON.stringify(evt.data)}
                </span>
              )}
            </div>
          ))
        )}
      </div>
    </SectionCard>
  );
}
