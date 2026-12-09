import { useState } from "react";
import {
  Activity,
  Cpu,
  GitBranch,
  GraduationCap,
  HeartPulse,
  Lightbulb,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { useAppContext } from "@/contexts/AppContext";
import { useImprovementsList } from "@/hooks/useImprovements";
import {
  useHealingEvents,
  useIntelligenceDiagnostics,
  useIntelligenceMutations,
  useIntelligenceOverview,
  useLearningInsights,
  useOptimizationsList,
  useResourceIntelligence,
} from "@/hooks/useIntelligence";

type CenterTab =
  | "system"
  | "healing"
  | "learning"
  | "proposals"
  | "modification"
  | "resources";

export function IntelligenceCenterPage() {
  const { isAuthenticated, isAdmin } = useAppContext();
  const [tab, setTab] = useState<CenterTab>("system");
  const [actionError, setActionError] = useState<string | null>(null);

  const overviewQuery = useIntelligenceOverview(isAuthenticated);
  const diagQuery = useIntelligenceDiagnostics(isAuthenticated);
  const healingQuery = useHealingEvents(isAuthenticated);
  const learningQuery = useLearningInsights(isAuthenticated);
  const proposalsQuery = useImprovementsList(isAuthenticated);
  const optimizationsQuery = useOptimizationsList(isAuthenticated);
  const resourcesQuery = useResourceIntelligence(isAuthenticated);
  const mutations = useIntelligenceMutations();

  const overview = overviewQuery.data;
  const diagnostics = diagQuery.data ?? [];
  const healingEvents = healingQuery.data ?? [];
  const learning = learningQuery.data;
  const proposals = proposalsQuery.data ?? [];
  const optimizations = optimizationsQuery.data ?? [];
  const resources = resourcesQuery.data;

  const tabs: Array<{ id: CenterTab; label: string; icon: typeof Activity }> = [
    { id: "system", label: "System Intelligence", icon: Activity },
    { id: "healing", label: "Self-Healing", icon: HeartPulse },
    { id: "learning", label: "Continuous Learning", icon: GraduationCap },
    { id: "proposals", label: "Improvement Proposals", icon: Lightbulb },
    { id: "modification", label: "Self-Modification", icon: GitBranch },
    { id: "resources", label: "Resource Intelligence", icon: Cpu },
  ];

  return (
    <div className="space-y-6">
      <SectionCard
        title="Autonomous Intelligence Center"
        subtitle="Real-time subsystem intelligence, controlled self-healing, continuous learning, versioned optimization, and resource governance"
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge
              tone={overview?.overall_status === "healthy" ? "success" : "warning"}
              label={overview?.overall_status ?? (isAuthenticated ? "loading" : "sign in required")}
            />
            {isAuthenticated && (
              <button
                type="button"
                onClick={() => void overviewQuery.refetch()}
                className="p-1.5 rounded-lg bg-surface-850 border border-slate-700 text-slate-300 hover:text-white"
                aria-label="Refresh intelligence"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        }
      >
        {!isAuthenticated ? (
          <p className="text-xs text-slate-400">
            Sign in from the header to inspect live autonomous system telemetry, self-healing events, and optimization experiments.
          </p>
        ) : (
          <div className="flex flex-wrap gap-2 text-xs">
            {tabs.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border ${
                  tab === id
                    ? "bg-accent-500/20 border-accent-500/50 text-white"
                    : "bg-surface-850 border-slate-800 text-slate-400 hover:text-white"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {label}
              </button>
            ))}
          </div>
        )}

        {actionError && (
          <div className="mt-3 p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {actionError}
          </div>
        )}
      </SectionCard>

      {isAuthenticated && tab === "system" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <SectionCard
            title="Subsystem Health & Queue State"
            subtitle="Observed backend health without exposing private user data"
          >
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
              {Object.entries(overview?.component_health ?? {}).map(([k, v]) => (
                <div key={k} className="p-3 rounded-lg bg-surface-850 border border-slate-800">
                  <div className="text-slate-400 capitalize">{k}</div>
                  <div className="text-sm font-semibold text-white mt-1 capitalize">{v}</div>
                </div>
              ))}
            </div>
            <div className="mt-4 text-xs text-slate-400">
              Active Workflows: {overview?.active_workflows.length ?? 0} | Pending Proposals:{" "}
              {overview?.pending_improvement_proposals.length ?? 0} | Tool Reliability:{" "}
              {overview ? `${Math.round(Number(overview.tool_status.reliability_rate ?? 1) * 100)}%` : "—"}
            </div>
          </SectionCard>

          <SectionCard
            title="Root-Cause Diagnostics"
            subtitle="Separates symptoms from probable root causes with confidence levels"
          >
            {diagnostics.length === 0 ? (
              <p className="text-xs text-emerald-300 py-4">No diagnostic incidents detected.</p>
            ) : (
              <div className="space-y-2.5 max-h-64 overflow-y-auto text-xs">
                {diagnostics.map((d) => (
                  <div key={d.incident_id} className="p-3 rounded-lg bg-surface-850 border border-slate-800 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-white">{d.affected_component}</span>
                      <StatusBadge
                        tone={d.risk_level === "critical" ? "error" : "warning"}
                        label={`${d.risk_level} (${Math.round(d.confidence * 100)}%)`}
                      />
                    </div>
                    <div className="text-slate-300">{d.detected_problem}</div>
                    <div className="text-slate-400">Root Cause: {d.probable_root_cause}</div>
                  </div>
                ))}
              </div>
            )}
          </SectionCard>
        </div>
      )}

      {isAuthenticated && tab === "healing" && (
        <SectionCard
          title="Controlled Self-Healing Activity"
          subtitle="Bounded, audited corrective actions gated by Autonomy Levels"
          actions={
            isAdmin && (
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  void mutations.triggerHeal
                    .mutateAsync({ target: "redis" })
                    .catch((e) => setActionError(e instanceof Error ? e.message : "Heal failed"));
                }}
                className="px-3 py-1.5 rounded-lg bg-accent-500 text-white text-xs font-medium"
              >
                Reinitialize Redis Pool
              </button>
            )
          }
        >
          {healingEvents.length === 0 ? (
            <p className="text-xs text-slate-400 py-6 text-center">
              No self-healing events recorded yet.
            </p>
          ) : (
            <div className="space-y-2 text-xs">
              {healingEvents.map((ev) => (
                <div key={ev.healing_id} className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between gap-4">
                  <div>
                    <div className="font-semibold text-white capitalize">
                      {ev.target} (Level {ev.autonomy_level})
                    </div>
                    <div className="text-slate-300 mt-0.5">{ev.action_taken}</div>
                  </div>
                  <StatusBadge
                    tone={ev.outcome === "healed" || ev.outcome === "fallback_applied" ? "success" : "warning"}
                    label={ev.outcome}
                  />
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      )}

      {isAuthenticated && tab === "learning" && (
        <SectionCard
          title="Continuous Learning & Evaluation Trends"
          subtitle={learning?.policy_note ?? "Operational metrics only; external model weights are never auto-trained"}
        >
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs mb-4">
            <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
              <div className="text-slate-400">Learning Signals Recorded</div>
              <div className="text-xl font-bold text-white mt-1">{learning?.total_signals ?? 0}</div>
            </div>
            <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
              <div className="text-slate-400">Workflow Completion Rate</div>
              <div className="text-xl font-bold text-white mt-1">
                {learning ? `${Math.round(learning.workflow_completion_rate * 100)}%` : "—"}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
              <div className="text-slate-400">Top Performing Agents</div>
              <div className="text-xl font-bold text-white mt-1">
                {learning?.top_performing_agents.length ?? 0}
              </div>
            </div>
          </div>
        </SectionCard>
      )}

      {isAuthenticated && tab === "proposals" && (
        <SectionCard
          title="Adaptive Agent Optimization Experiments & Proposals"
          subtitle="Versioned, evidence-backed changes with explicit administrator approval and rollback"
        >
          {optimizations.length === 0 ? (
            <p className="text-xs text-slate-400 py-6 text-center">
              No optimization experiments queued.
            </p>
          ) : (
            <div className="space-y-3 text-xs">
              {optimizations.map((opt) => (
                <div key={opt.experiment_id} className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="font-semibold text-white">
                      [{opt.version_tag}] {opt.target_area}: {opt.target_component}
                    </div>
                    <div className="text-slate-300 mt-0.5">{opt.expected_benefit}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge
                      tone={opt.approval_status === "approved" ? "success" : "info"}
                      label={opt.approval_status}
                    />
                    {isAdmin && opt.approval_status === "pending" && (
                      <button
                        type="button"
                        onClick={() =>
                          void mutations.decideOptimization.mutateAsync({
                            id: opt.experiment_id,
                            approve: true,
                          })
                        }
                        className="px-2.5 py-1 rounded bg-emerald-600 text-white"
                      >
                        Approve
                      </button>
                    )}
                    {isAdmin && opt.approval_status === "approved" && (
                      <button
                        type="button"
                        onClick={() =>
                          void mutations.rollbackOptimization.mutateAsync(opt.experiment_id)
                        }
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-surface-950 border border-slate-700 text-slate-200"
                      >
                        <RotateCcw className="w-3 h-3" />
                        Rollback
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      )}

      {isAuthenticated && tab === "modification" && (
        <SectionCard
          title="Isolated Self-Modification Pipeline"
          subtitle="All code improvements execute in sandbox branches and await human approval before deployment"
          actions={<ShieldCheck className="w-4 h-4 text-emerald-400" />}
        >
          {proposals.length === 0 ? (
            <p className="text-xs text-slate-400 py-6 text-center">
              No staged self-modification proposals yet.
            </p>
          ) : (
            <div className="space-y-2.5 text-xs">
              {proposals.map((p) => (
                <div key={p.change_id} className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between gap-3">
                  <div>
                    <div className="font-semibold text-white">{p.title}</div>
                    <div className="text-slate-400 mt-0.5">
                      Tests: {p.test_status} | Approval: {p.approval_status} | Deploy: {p.deployment_status}
                    </div>
                  </div>
                  <StatusBadge tone={p.test_status === "passed" ? "success" : "info"} label={p.risk_level} />
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      )}

      {isAuthenticated && tab === "resources" && (
        <SectionCard
          title="Cost & Resource Intelligence"
          subtitle={resources?.safety_note ?? "Tracks usage and recommends efficiency without sacrificing security"}
        >
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs mb-4">
            <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
              <div className="text-slate-400">Concurrent Workflows</div>
              <div className="text-xl font-bold text-white mt-1">
                {resources
                  ? `${resources.concurrent_workflows} / ${resources.limits.max_concurrent_workflows}`
                  : "0 / 6"}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
              <div className="text-slate-400">Max Tokens / Task Limit</div>
              <div className="text-xl font-bold text-white mt-1">
                {resources?.limits.max_tokens_per_task ?? 50000}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-surface-850 border border-slate-800">
              <div className="text-slate-400">Active Recommendations</div>
              <div className="text-xl font-bold text-white mt-1">
                {resources?.recommendations.length ?? 0}
              </div>
            </div>
          </div>
          {(resources?.recommendations ?? []).map((rec) => (
            <div key={rec.recommendation_id} className="p-3 rounded-lg bg-surface-850 border border-slate-800 text-xs mb-2">
              <div className="font-semibold text-white">{rec.title}</div>
              <div className="text-slate-400 mt-0.5">{rec.recommended_action}</div>
            </div>
          ))}
        </SectionCard>
      )}
    </div>
  );
}
