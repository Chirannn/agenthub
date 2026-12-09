import { Clock, Inbox } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import type { WebSocketMonitorEvent } from "@/types/system";

interface RecentActivityPanelProps {
  wsEvents: WebSocketMonitorEvent[];
}

export function RecentActivityPanel({ wsEvents }: RecentActivityPanelProps) {
  return (
    <SectionCard
      title="Recent Activity"
      subtitle="Real-time monitor events and platform telemetry"
    >
      {wsEvents.length === 0 ? (
        <div className="py-10 px-4 text-center rounded-lg border border-dashed border-slate-800 bg-surface-850/50">
          <Inbox className="w-8 h-8 text-slate-500 mx-auto mb-2.5" />
          <p className="text-sm font-medium text-slate-300">
            No task executions recorded yet
          </p>
          <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">
            Live WebSocket events and multi-agent execution updates will appear here.
          </p>
        </div>
      ) : (
        <ul className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
          {wsEvents.map((evt, index) => (
            <li
              key={`${evt.timestamp}-${index}`}
              className="p-3 rounded-lg bg-surface-850 border border-slate-800/80 flex items-start justify-between gap-3"
            >
              <div className="min-w-0">
                <span className="text-xs font-mono text-cyan-300">
                  {evt.event}
                </span>
                {evt.data && (
                  <pre className="text-[11px] text-slate-400 font-mono mt-1 overflow-x-auto">
                    {JSON.stringify(evt.data)}
                  </pre>
                )}
              </div>
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-500 shrink-0">
                <Clock className="w-3 h-3" />
                {new Date(evt.timestamp).toLocaleTimeString()}
              </span>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}
