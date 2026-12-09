import { Activity, Bot, Cpu, Database, RefreshCw } from "lucide-react";
import { AgentStatusCards } from "@/components/agents/AgentStatusCards";
import { RecentActivityPanel } from "@/components/dashboard/RecentActivityPanel";
import { SystemStatusPanel } from "@/components/dashboard/SystemStatusPanel";
import { ProviderCards } from "@/components/models/ProviderCards";
import { useMonitorSocket } from "@/hooks/useMonitorSocket";
import { useSystemStatus, useRuntimeHealth, useVerifyProvider } from "@/hooks/useSystemStatus";

export function DashboardPage() {
  const { data, isLoading, isError, error, refetch, isFetching } =
    useSystemStatus(false);
  const {
    data: runtimeHealth,
    refetch: refetchRuntime,
    isFetching: isFetchingRuntime,
  } = useRuntimeHealth();
  const verifyProvider = useVerifyProvider();
  const { events } = useMonitorSocket(true);

  const dbAvailable = data?.infrastructure.database.available ?? false;
  const configuredProviders =
    data?.ai_providers.filter((p) => p.configured).length ?? 0;
  const totalProviders = data?.ai_providers.length ?? 2;
  const agentModulesCount = data?.architecture.agent_modules.length ?? 9;

  return (
    <div className="space-y-6">
      {/* Studio Overview Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl sm:text-2xl font-bold text-white tracking-tight">
            System Telemetry &amp; Control
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Real-time infrastructure health, AI providers, and active agent modules
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            void refetch();
            void refetchRuntime();
          }}
          disabled={isFetching || isFetchingRuntime}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-surface-900 hover:bg-surface-850 border border-slate-800 hover:border-accent-500/40 text-xs font-medium text-slate-200 transition-all disabled:opacity-50 shadow-sm"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 text-accent-400 ${
              isFetching || isFetchingRuntime ? "animate-spin" : ""
            }`}
          />
          Re-check Infrastructure
        </button>
      </div>

      {/* Top KPI Bento row derived strictly from verified runtime status */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="card-surface p-5 relative overflow-hidden">
          <div className="absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r from-accent-500 to-accent-cyan" />
          <div className="flex items-center justify-between">
            <div>
              <div className="text-[11px] font-mono uppercase tracking-wider text-slate-400">
                Platform Phase
              </div>
              <div className="font-display text-base sm:text-lg font-semibold text-white mt-1.5">
                {data?.architecture.phase ?? "Phase 10 — Final Release"}
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-accent-500/15 border border-accent-500/25 text-accent-400">
              <Activity className="w-5 h-5" />
            </div>
          </div>
        </div>

        <div className="card-surface p-5 relative overflow-hidden">
          <div className="absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r from-cyan-500 to-blue-500" />
          <div className="flex items-center justify-between">
            <div>
              <div className="text-[11px] font-mono uppercase tracking-wider text-slate-400">
                SQLite Storage
              </div>
              <div className="font-display text-base sm:text-lg font-semibold text-white mt-1.5">
                {isLoading
                  ? "Checking..."
                  : dbAvailable
                  ? "Connected"
                  : "Unavailable"}
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-cyan-500/15 border border-cyan-500/25 text-cyan-400">
              <Database className="w-5 h-5" />
            </div>
          </div>
        </div>

        <div className="card-surface p-5 relative overflow-hidden">
          <div className="absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r from-emerald-500 to-teal-500" />
          <div className="flex items-center justify-between">
            <div>
              <div className="text-[11px] font-mono uppercase tracking-wider text-slate-400">
                Cloud AI Providers
              </div>
              <div className="font-display text-base sm:text-lg font-semibold text-white mt-1.5">
                {configuredProviders} / {totalProviders} Configured
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-emerald-500/15 border border-emerald-500/25 text-emerald-400">
              <Cpu className="w-5 h-5" />
            </div>
          </div>
        </div>

        <div className="card-surface p-5 relative overflow-hidden">
          <div className="absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r from-indigo-500 to-purple-500" />
          <div className="flex items-center justify-between">
            <div>
              <div className="text-[11px] font-mono uppercase tracking-wider text-slate-400">
                Agent Modules
              </div>
              <div className="font-display text-base sm:text-lg font-semibold text-white mt-1.5">
                {agentModulesCount} Scaffolded
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-indigo-500/15 border border-indigo-500/25 text-indigo-300">
              <Bot className="w-5 h-5" />
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <SystemStatusPanel
          data={data}
          runtimeHealth={runtimeHealth}
          isLoading={isLoading}
          isError={isError}
          errorMessage={error instanceof Error ? error.message : undefined}
        />
        <RecentActivityPanel wsEvents={events} />
      </div>

      <ProviderCards
        providers={data?.ai_providers ?? []}
        onVerify={(slug) => verifyProvider.mutate(slug)}
        verifyingSlug={
          verifyProvider.isPending ? verifyProvider.variables ?? null : null
        }
      />

      <AgentStatusCards />
    </div>
  );
}
