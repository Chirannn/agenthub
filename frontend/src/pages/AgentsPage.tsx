import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Bot,
  History,
  Inbox,
  MessageSquareShare,
  Power,
  ShieldAlert,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge, type BadgeTone } from "@/components/common/StatusBadge";
import { usePerformanceSummary } from "@/hooks/useImprovements";
import { useAppContext } from "@/contexts/AppContext";
import {
  useAgentCommunicationLogs,
  useAgentExecutionLogs,
  useAgents,
} from "@/hooks/useAgents";
import { agentService } from "@/services/agentService";
import { apiClient } from "@/services/apiClient";
import { useQuery, useQueryClient } from "@tanstack/react-query";

function statusTone(status: string, enabled: boolean): BadgeTone {
  if (!enabled) return "neutral";
  switch (status) {
    case "COMPLETED":
    case "IDLE":
      return "success";
    case "PROCESSING":
    case "VALIDATING":
    case "RECEIVED":
      return "info";
    case "WAITING":
    case "CANCELLED":
      return "warning";
    case "FAILED":
      return "error";
    default:
      return "neutral";
  }
}

export function AgentsPage() {
  const queryClient = useQueryClient();
  const { isAuthenticated } = useAppContext();
  const agentsQuery = useAgents();
  const execLogsQuery = useAgentExecutionLogs();
  const commLogsQuery = useAgentCommunicationLogs();
  const perfQuery = usePerformanceSummary(isAuthenticated);
  const qualityQuery = useQuery({
    queryKey: ["agents", "quality"],
    queryFn: async () => {
      const { data } = await apiClient.get<{
        underperforming_agents: string[];
        recommendations: string[];
        agents: Array<{
          slug: string;
          completed_count: number;
          failed_count: number;
          total_tokens: number;
          avg_duration_ms: number;
          health_status: string;
        }>;
      }>("/agents/quality");
      return data;
    },
    staleTime: 10000,
  });
  const qualityBySlug = Object.fromEntries(
    (qualityQuery.data?.agents ?? []).map((a) => [a.slug, a])
  );
  const perfBySlug = Object.fromEntries(
    (perfQuery.data?.agents ?? []).map((a) => [a.agent_slug, a])
  );
  const [toggleError, setToggleError] = useState<string | null>(null);
  const [togglingSlug, setTogglingSlug] = useState<string | null>(null);

  const handleToggleEnabled = async (slug: string, currentEnabled: boolean) => {
    setToggleError(null);
    setTogglingSlug(slug);
    try {
      await agentService.updateConfig(slug, { enabled: !currentEnabled });
      await queryClient.invalidateQueries({ queryKey: ["agents"] });
    } catch (err) {
      setToggleError(
        err instanceof Error
          ? err.message
          : "Authentication required to change agent configuration."
      );
    } finally {
      setTogglingSlug(null);
    }
  };

  const agents = agentsQuery.data ?? [];
  const execLogs = execLogsQuery.data ?? [];
  const commLogs = commLogsQuery.data ?? [];

  return (
    <div className="space-y-6">
      <SectionCard
        title="Specialized AI Agent Registry"
        subtitle="Live metadata, model assignments, capabilities, and lifecycle status for all 9 registered agents"
        actions={
          <StatusBadge
            tone={agents.length === 9 ? "success" : "neutral"}
            label={`${agents.length} Registered`}
          />
        }
      >
        {toggleError && (
          <div className="mb-4 p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            <span>{toggleError}</span>
          </div>
        )}

        {agentsQuery.isLoading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {[1, 2, 3].map((i) => (
              <div
                key={i}
                className="h-44 rounded-xl bg-surface-850 border border-slate-800 animate-pulse"
              />
            ))}
          </div>
        ) : agentsQuery.isError ? (
          <div className="p-4 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            Unable to load agents from backend API. Ensure FastAPI is running.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {agents.map((agent) => (
              <div
                key={agent.slug}
                className="p-4 rounded-xl bg-surface-850 border border-slate-800/90 flex flex-col justify-between gap-4 hover:border-slate-700 transition-colors"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="p-2 rounded-lg bg-accent-500/10 border border-accent-500/25 text-accent-400 shrink-0">
                        <Bot className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <h3 className="text-sm font-semibold text-white truncate">
                          {agent.name}
                        </h3>
                        <span className="text-[11px] text-slate-400 block truncate">
                          {agent.role}
                        </span>
                      </div>
                    </div>
                    <StatusBadge
                      tone={statusTone(agent.status, agent.enabled)}
                      label={agent.enabled ? agent.status : "DISABLED"}
                    />
                  </div>

                  <p className="text-xs text-slate-400 leading-relaxed">
                    {agent.description}
                  </p>

                  <div className="flex flex-wrap gap-1.5">
                    {agent.capabilities.slice(0, 4).map((cap) => (
                      <span
                        key={cap}
                        className="px-2 py-0.5 rounded bg-surface-950 border border-slate-800 text-[10px] font-mono text-slate-300"
                      >
                        {cap}
                      </span>
                    ))}
                  </div>

                  <div className="pt-2 border-t border-slate-800/80 grid grid-cols-2 gap-2 text-[11px]">
                    <div>
                      <span className="text-slate-500 block">Provider / Model</span>
                      <span className="text-slate-200 font-mono truncate block">
                        {agent.assigned_provider || "—"} /{" "}
                        {agent.assigned_model || "unset"}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Last Execution</span>
                      <span className="text-slate-200 font-mono truncate block">
                        {agent.last_execution_at
                          ? new Date(agent.last_execution_at).toLocaleTimeString()
                          : "Never"}
                      </span>
                    </div>
                  </div>
                  {(() => {
                    const perf = perfBySlug[agent.slug];
                    const qual = qualityBySlug[agent.slug];
                    if (!perf && !qual) return null;
                    return (
                      <div className="text-[11px] font-mono text-cyan-400 pt-1 space-y-0.5">
                        {perf && (
                          <div>
                            Success {Math.round(perf.success_rate * 100)}% · Avg{" "}
                            {perf.avg_duration_ms}ms · Runs {perf.total_executions}
                          </div>
                        )}
                        {qual && (
                          <div className="text-slate-400">
                            OK {qual.completed_count} · Fail {qual.failed_count} ·{" "}
                            {qual.total_tokens} tok · {qual.health_status}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>

                <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
                  <button
                    type="button"
                    disabled={togglingSlug === agent.slug}
                    onClick={() =>
                      void handleToggleEnabled(agent.slug, agent.enabled)
                    }
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors disabled:opacity-50 ${
                      agent.enabled
                        ? "bg-surface-800 hover:bg-surface-700 border-slate-700 text-slate-200"
                        : "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/30 text-emerald-300"
                    }`}
                  >
                    <Power className="w-3.5 h-3.5" />
                    {agent.enabled ? "Disable" : "Enable"}
                  </button>

                  <Link
                    to={`/agents/${agent.slug}`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent-500/15 hover:bg-accent-500/25 border border-accent-500/30 text-xs font-medium text-accent-300 transition-colors"
                  >
                    Details & Run
                    <ArrowRight className="w-3.5 h-3.5" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <SectionCard
          title="Agent Execution History"
          subtitle="Verified agent runs recorded by the backend execution engine"
          actions={<History className="w-4 h-4 text-slate-400" />}
        >
          {execLogs.length === 0 ? (
            <div className="py-8 text-center rounded-lg border border-dashed border-slate-800 bg-surface-850/40 text-xs text-slate-400">
              <Inbox className="w-6 h-6 text-slate-500 mx-auto mb-2" />
              No agent executions recorded yet.
            </div>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1 text-xs">
              {execLogs.map((item) => (
                <div
                  key={item.execution_id}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="font-mono text-white">
                      {item.agent_slug} ·{" "}
                      <span className="text-slate-400">{item.duration_ms}ms</span>
                    </div>
                    <div className="text-[11px] text-slate-400 truncate">
                      {item.provider || "local"} / {item.model || "n/a"} ·{" "}
                      {item.usage?.total_tokens ?? 0} tokens
                    </div>
                  </div>
                  <StatusBadge
                    tone={item.status === "COMPLETED" ? "success" : "error"}
                    label={item.status}
                  />
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="Inter-Agent Communication Logs"
          subtitle="Structured AgentMessageEnvelope handoffs and reports"
          actions={<MessageSquareShare className="w-4 h-4 text-slate-400" />}
        >
          {commLogs.length === 0 ? (
            <div className="py-8 text-center rounded-lg border border-dashed border-slate-800 bg-surface-850/40 text-xs text-slate-400">
              <Inbox className="w-6 h-6 text-slate-500 mx-auto mb-2" />
              No inter-agent messages recorded yet.
            </div>
          ) : (
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1 text-xs">
              {commLogs.map((msg) => (
                <div
                  key={msg.message_id}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800 space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-cyan-300">
                      {msg.sender_agent} → {msg.receiver_agent}
                    </span>
                    <StatusBadge tone="info" label={msg.message_type} />
                  </div>
                  <div className="text-[11px] text-slate-400 font-mono truncate">
                    {JSON.stringify(msg.payload)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
