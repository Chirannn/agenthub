import { useState } from "react";
import { Download } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { useAppContext } from "@/contexts/AppContext";
import { useAnalyticsOverview, useProjectsList } from "@/hooks/usePlatform";

export function AnalyticsPage() {
  const { isAuthenticated } = useAppContext();
  const [projectFilter, setProjectFilter] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");

  const projectsQuery = useProjectsList(false);
  const analyticsQuery = useAnalyticsOverview({
    project_id: projectFilter || undefined,
    agent_slug: agentFilter || undefined,
    date_from: dateFrom || undefined,
  });

  const data = analyticsQuery.data;

  const handleExportJson = () => {
    if (!data) return;
    const blob = new Blob([JSON.stringify(data, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "agenthub-analytics.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!isAuthenticated) {
    return (
      <SectionCard
        title="Platform Analytics"
        subtitle="Sign in from the header to inspect real task, agent, tool, and AI usage telemetry"
      >
        <p className="text-xs text-slate-400 py-8 text-center">
          Analytics are computed strictly from authorized backend execution records.
        </p>
      </SectionCard>
    );
  }

  return (
    <div className="space-y-6">
      <SectionCard
        title="Analytics Filters & Export"
        subtitle="All metrics are derived from actual recorded tasks, agent executions, tools, and provider telemetry"
        actions={
          <button
            type="button"
            onClick={handleExportJson}
            disabled={!data}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent-500 text-white text-xs font-medium disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            Export JSON
          </button>
        }
      >
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <select
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
            aria-label="Filter analytics by project"
            className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
          >
            <option value="">All Projects</option>
            {(projectsQuery.data ?? []).map((p) => (
              <option key={p.project_id} value={p.project_id}>
                {p.name}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={agentFilter}
            onChange={(e) => setAgentFilter(e.target.value)}
            placeholder="Filter by agent slug (e.g., research)"
            className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
          />
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            aria-label="Filter from date"
            className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
          />
        </div>
      </SectionCard>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        <SectionCard title="Tasks Completed">
          <div className="text-2xl font-bold text-white">
            {data?.tasks.completed_tasks ?? 0} / {data?.tasks.total_tasks ?? 0}
          </div>
          <p className="text-xs text-slate-400 mt-1">
            {data?.tasks.failed_tasks ?? 0} failed · {data?.tasks.cancelled_tasks ?? 0}{" "}
            cancelled
          </p>
        </SectionCard>
        <SectionCard title="Avg Task Duration">
          <div className="text-2xl font-bold text-white">
            {data?.tasks.avg_completion_duration_ms ?? 0} ms
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Parallelism:{" "}
            {Math.round((data?.tasks.parallel_execution_frequency ?? 0) * 100)}% ·
            Ver pass: {Math.round((data?.tasks.verification_pass_rate ?? 1) * 100)}%
          </p>
        </SectionCard>
        <SectionCard title="Tool Executions">
          <div className="text-2xl font-bold text-white">
            {data?.tools.total_executions ?? 0}
          </div>
          <p className="text-xs text-slate-400 mt-1">
            {data?.tools.successful_executions ?? 0} succeeded ·{" "}
            {data?.tools.failed_executions ?? 0} failed
          </p>
        </SectionCard>
        <SectionCard title="AI Usage & Tokens">
          <div className="text-2xl font-bold text-white">
            {data?.usage.total_tokens ?? 0}
          </div>
          <p className="text-xs text-slate-400 mt-1">
            {data?.usage.total_requests ?? 0} request(s) · Cost:{" "}
            {data?.usage.estimated_cost_usd != null
              ? `$${data.usage.estimated_cost_usd.toFixed(4)}`
              : "N/A"}
          </p>
        </SectionCard>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <SectionCard title="Agent Utilization & Reliability">
          {!data || data.agents.agents.length === 0 ? (
            <p className="text-xs text-slate-400 py-6 text-center">
              No agent executions recorded yet.
            </p>
          ) : (
            <div className="space-y-2 text-xs">
              {data.agents.agents.map((ag) => (
                <div
                  key={ag.agent_slug}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between"
                >
                  <div>
                    <div className="font-semibold text-white">{ag.agent_slug}</div>
                    <div className="text-[11px] text-slate-400">
                      {ag.total_executions} run(s) · {ag.avg_duration_ms}ms avg ·{" "}
                      {ag.total_tokens} tokens
                    </div>
                  </div>
                  <StatusBadge
                    tone={ag.success_rate >= 0.8 ? "success" : "warning"}
                    label={`${Math.round(ag.success_rate * 100)}%`}
                  />
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="Most Frequently Used Tools">
          {!data || data.tools.top_tools.length === 0 ? (
            <p className="text-xs text-slate-400 py-6 text-center">
              No tool executions recorded yet.
            </p>
          ) : (
            <div className="space-y-2 text-xs">
              {data.tools.top_tools.map((t) => (
                <div
                  key={t.tool_name}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between"
                >
                  <span className="font-mono text-white">{t.tool_name}</span>
                  <StatusBadge tone="info" label={`${t.count} runs`} />
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>
    </div>
  );
}
