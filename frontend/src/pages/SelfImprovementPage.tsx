import { useState } from "react";
import {
  Activity,
  Check,
  Cpu,
  FlaskConical,
  GitCompare,
  KeyRound,
  RefreshCw,
  Rocket,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import {
  useAutonomySettings,
  useEvaluationsList,
  useImprovementMutations,
  useImprovementsList,
  usePerformanceSummary,
} from "@/hooks/useImprovements";
import {
  getStoredAccessToken,
  modelService,
  setStoredAccessToken,
} from "@/services/modelService";
import type { ImprovementProposalItem } from "@/types/improvements";

type TabId = "dashboard" | "proposals" | "changes" | "autonomy";

export function SelfImprovementPage() {
  const [activeTab, setActiveTab] = useState<TabId>("dashboard");
  const [hasToken, setHasToken] = useState(() => Boolean(getStoredAccessToken()));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [selectedProposal, setSelectedProposal] =
    useState<ImprovementProposalItem | null>(null);
  const [decisionComment, setDecisionComment] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  const perfQuery = usePerformanceSummary(hasToken);
  const improvementsQuery = useImprovementsList(hasToken);
  const evaluationsQuery = useEvaluationsList(hasToken);
  const autonomyQuery = useAutonomySettings(hasToken);
  const mutations = useImprovementMutations();

  const summary = perfQuery.data;
  const proposals = improvementsQuery.data ?? [];
  const evaluations = evaluationsQuery.data ?? [];
  const autonomy = autonomyQuery.data;

  const activeProposal =
    proposals.find((p) => p.change_id === selectedProposal?.change_id) ??
    selectedProposal ??
    proposals[0] ??
    null;

  const pendingApprovals = proposals.filter((p) => p.approval_status === "pending");

  const handleLogin = async () => {
    setAuthError(null);
    try {
      await modelService.loginForConfig(email, password);
      setHasToken(true);
      setPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
    }
  };

  const runAction = async (fn: () => Promise<unknown>) => {
    setActionError(null);
    try {
      await fn();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Operation failed.");
    }
  };

  return (
    <div className="space-y-6">
      <SectionCard
        title="Self-Improvement Center & Performance Intelligence"
        subtitle="Real-time agent reliability, bounded self-evaluation, sandboxed patch validation, and administrator-gated change management"
        actions={
          <div className="flex items-center gap-2 text-xs">
            <StatusBadge
              tone={autonomy ? "info" : "neutral"}
              label={
                autonomy ? `Autonomy L${autonomy.autonomy_level}` : "Autonomy L2"
              }
            />
            {hasToken && (
              <button
                type="button"
                onClick={() => void runAction(() => mutations.analyze.mutateAsync())}
                disabled={mutations.analyze.isPending}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {mutations.analyze.isPending ? "Analyzing..." : "Analyze Telemetry"}
              </button>
            )}
          </div>
        }
      >
        {!hasToken ? (
          <div className="p-4 rounded-xl bg-surface-950 border border-slate-800 space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-white">
              <KeyRound className="w-4 h-4 text-accent-400" />
              Authenticate to View Performance & Manage Proposals
            </div>
            <p className="text-slate-400">
              Performance telemetry, self-evaluation logs, autonomy controls, and change
              approvals require an authenticated session. Administrative actions require
              the <code className="text-slate-200">admin</code> role.
            </p>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Email"
                className="px-3 py-2 rounded-lg bg-surface-850 border border-slate-700 text-white"
              />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                className="px-3 py-2 rounded-lg bg-surface-850 border border-slate-700 text-white"
              />
              <button
                type="button"
                onClick={() => void handleLogin()}
                className="px-3 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium"
              >
                Sign In
              </button>
            </div>
            {authError && <p className="text-rose-400">{authError}</p>}
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2 text-xs">
              {(
                [
                  ["dashboard", "Dashboard", Activity],
                  ["proposals", `Proposals (${proposals.length})`, GitCompare],
                  ["changes", "Change Management", Rocket],
                  ["autonomy", "Autonomy Controls", ShieldCheck],
                ] as const
              ).map(([id, label, Icon]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveTab(id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border transition-colors ${
                    activeTab === id
                      ? "bg-accent-500/20 border-accent-500/50 text-white"
                      : "bg-surface-850 border-slate-800 text-slate-400 hover:text-white"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {label}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => {
                setStoredAccessToken(null);
                setHasToken(false);
              }}
              className="text-xs text-slate-400 hover:text-white"
            >
              Sign out
            </button>
          </div>
        )}

        {actionError && (
          <div className="mt-3 p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {actionError}
          </div>
        )}
      </SectionCard>

      {hasToken && activeTab === "dashboard" && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            <SectionCard title="Agent Success Rate">
              <div className="text-2xl font-bold text-white">
                {summary
                  ? `${Math.round(summary.overall_agent_success_rate * 100)}%`
                  : "—"}
              </div>
              <p className="text-xs text-slate-400 mt-1">
                {summary?.total_agent_executions ?? 0} total execution(s) ·{" "}
                {summary?.external_failures_isolated ?? 0} external outage(s) isolated
              </p>
            </SectionCard>
            <SectionCard title="Workflow Reliability">
              <div className="text-2xl font-bold text-white">
                {summary
                  ? `${Math.round(summary.workflow_metrics.workflow_success_rate * 100)}%`
                  : "—"}
              </div>
              <p className="text-xs text-slate-400 mt-1">
                {summary?.workflow_metrics.completed_workflows ?? 0}/
                {summary?.workflow_metrics.total_workflows ?? 0} completed ·{" "}
                {summary?.workflow_metrics.replanned_workflows ?? 0} replanned
              </p>
            </SectionCard>
            <SectionCard title="Failure Recovery">
              <div className="text-2xl font-bold text-white">
                {summary
                  ? `${Math.round(summary.recovery_statistics.recovery_rate * 100)}%`
                  : "—"}
              </div>
              <p className="text-xs text-slate-400 mt-1">
                {summary?.recovery_statistics.recovered_count ?? 0}/
                {summary?.recovery_statistics.total_incidents ?? 0} incident(s) recovered
              </p>
            </SectionCard>
            <SectionCard title="Proposals & Approvals">
              <div className="text-2xl font-bold text-white">
                {proposals.length}
              </div>
              <p className="text-xs text-slate-400 mt-1">
                {pendingApprovals.length} pending review · {evaluations.length}{" "}
                evaluation(s)
              </p>
            </SectionCard>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <SectionCard
              title="Agent Performance Telemetry"
              subtitle="Historical reliability excluding upstream external outages"
            >
              {!summary || summary.agents.length === 0 ? (
                <p className="text-xs text-slate-400 py-6 text-center">
                  No agent executions recorded yet. Run a workflow in Task Monitor to
                  populate live metrics.
                </p>
              ) : (
                <div className="space-y-2 text-xs max-h-80 overflow-y-auto pr-1">
                  {summary.agents.map((ag) => (
                    <div
                      key={ag.agent_slug}
                      className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between gap-3"
                    >
                      <div>
                        <div className="font-semibold text-white flex items-center gap-2">
                          <Cpu className="w-3.5 h-3.5 text-accent-400" />
                          {ag.agent_slug}
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5">
                          {ag.total_executions} run(s) · avg {ag.avg_duration_ms}ms ·{" "}
                          {ag.total_tokens} tokens · ver pass{" "}
                          {Math.round(ag.verification_pass_rate * 100)}%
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

            <SectionCard
              title="Failure Patterns & Self-Evaluations"
              subtitle="Detected failure categories and recent task evaluation scores"
            >
              <div className="space-y-4 text-xs">
                <div>
                  <div className="font-semibold text-slate-300 mb-2">
                    Failure Patterns
                  </div>
                  {!summary ||
                  Object.keys(summary.recovery_statistics.failure_patterns)
                    .length === 0 ? (
                    <p className="text-slate-500">No failure incidents detected.</p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {Object.entries(
                        summary.recovery_statistics.failure_patterns
                      ).map(([type, count]) => (
                        <span
                          key={type}
                          className="px-2.5 py-1 rounded-md bg-surface-850 border border-slate-700 font-mono text-[11px] text-amber-300"
                        >
                          {type}: {count}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <div className="font-semibold text-slate-300 mb-2">
                    Recent Self-Evaluations
                  </div>
                  {evaluations.length === 0 ? (
                    <p className="text-slate-500">No evaluations recorded yet.</p>
                  ) : (
                    <div className="space-y-2 max-h-52 overflow-y-auto pr-1">
                      {evaluations.slice(0, 6).map((ev) => (
                        <div
                          key={ev.evaluation_id}
                          className="p-2.5 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between gap-2"
                        >
                          <div>
                            <div className="font-mono text-[11px] text-slate-200">
                              Task {ev.task_id.slice(0, 8)}…
                            </div>
                            <div className="text-[11px] text-slate-400">
                              Quality {Math.round(ev.quality_score * 100)}% ·
                              Confidence {Math.round(ev.confidence_score * 100)}%
                            </div>
                          </div>
                          <StatusBadge
                            tone={
                              ev.evaluation_status === "PASS"
                                ? "success"
                                : ev.evaluation_status === "FAIL"
                                ? "error"
                                : "warning"
                            }
                            label={ev.evaluation_status}
                          />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </SectionCard>
          </div>
        </>
      )}

      {hasToken && (activeTab === "proposals" || activeTab === "changes") && (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          <SectionCard
            title="Tracked Improvement Proposals"
            subtitle={`${proposals.length} proposal(s)`}
            actions={
              <button
                type="button"
                onClick={() => void improvementsQuery.refetch()}
                className="text-xs text-slate-400 hover:text-white inline-flex items-center gap-1"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
            }
          >
            {proposals.length === 0 ? (
              <p className="text-xs text-slate-400 py-8 text-center">
                No improvement proposals generated yet. Click &ldquo;Analyze
                Telemetry&rdquo; once execution data reveals recurring issues.
              </p>
            ) : (
              <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1">
                {proposals.map((p) => (
                  <button
                    key={p.change_id}
                    type="button"
                    onClick={() => setSelectedProposal(p)}
                    className={`w-full text-left p-3 rounded-lg border text-xs transition-colors ${
                      activeProposal?.change_id === p.change_id
                        ? "bg-accent-500/15 border-accent-500/40 text-white"
                        : "bg-surface-850 border-slate-800 text-slate-300 hover:border-slate-700"
                    }`}
                  >
                    <div className="font-semibold">{p.title}</div>
                    <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
                      <StatusBadge tone="neutral" label={p.category} />
                      <StatusBadge
                        tone={
                          p.test_status === "passed"
                            ? "success"
                            : p.test_status === "failed"
                            ? "error"
                            : "warning"
                        }
                        label={`test:${p.test_status}`}
                      />
                      <StatusBadge
                        tone={
                          p.approval_status === "approved"
                            ? "success"
                            : p.approval_status === "rejected"
                            ? "error"
                            : "warning"
                        }
                        label={p.approval_status}
                      />
                    </div>
                  </button>
                ))}
              </div>
            )}
          </SectionCard>

          <div className="xl:col-span-2">
            {!activeProposal ? (
              <SectionCard title="Proposal & Patch Inspector">
                <p className="text-xs text-slate-400 py-10 text-center">
                  Select a proposal to inspect evidence, proposed diff, sandbox
                  validation output, and change management controls.
                </p>
              </SectionCard>
            ) : (
              <SectionCard
                title={activeProposal.title}
                subtitle={`ID: ${activeProposal.change_id} · Risk: ${activeProposal.risk_level} · Deployment: ${activeProposal.deployment_status}`}
              >
                <div className="space-y-4 text-xs">
                  <div className="p-3 rounded-lg bg-surface-950 border border-slate-800 space-y-1.5">
                    <div className="font-semibold text-slate-200">
                      Problem Identified
                    </div>
                    <p className="text-slate-300">
                      {activeProposal.problem_description}
                    </p>
                    <div className="font-semibold text-slate-200 pt-2">
                      Proposed Modification & Expected Benefit
                    </div>
                    <p className="text-slate-300">
                      {activeProposal.proposed_modification} —{" "}
                      {activeProposal.expected_benefit}
                    </p>
                    <div className="font-semibold text-slate-200 pt-2">
                      Rollback Plan
                    </div>
                    <p className="text-slate-400">{activeProposal.rollback_plan}</p>
                  </div>

                  {activeProposal.patches.length > 0 && (
                    <div className="space-y-2">
                      <div className="font-semibold text-slate-200">
                        Proposed Patch & Regression Check (Read-Only Preview)
                      </div>
                      {activeProposal.patches.map((patch, idx) => (
                        <div
                          key={`${patch.file_path}-${idx}`}
                          className="p-3 rounded-lg bg-surface-950 border border-slate-800 space-y-2 font-mono text-[11px]"
                        >
                          <div className="text-cyan-400">{patch.file_path}</div>
                          {patch.unified_diff && (
                            <pre className="text-slate-300 whitespace-pre-wrap overflow-x-auto">
                              {patch.unified_diff}
                            </pre>
                          )}
                          {patch.regression_test_code && (
                            <pre className="text-emerald-300/90 whitespace-pre-wrap overflow-x-auto border-t border-slate-800 pt-2">
                              {patch.regression_test_code}
                            </pre>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  {activeProposal.validation && (
                    <div className="p-3 rounded-lg bg-surface-950 border border-slate-800 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-slate-200">
                          Sandbox Validation Result
                        </span>
                        <StatusBadge
                          tone={activeProposal.validation.passed ? "success" : "error"}
                          label={
                            activeProposal.validation.passed ? "PASSED" : "FAILED"
                          }
                        />
                      </div>
                      <pre className="font-mono text-[11px] text-slate-300 whitespace-pre-wrap">
                        {activeProposal.validation.stdout ||
                          activeProposal.validation.stderr ||
                          "Completed"}
                      </pre>
                    </div>
                  )}

                  <div className="space-y-2 pt-2 border-t border-slate-800">
                    <input
                      type="text"
                      value={decisionComment}
                      onChange={(e) => setDecisionComment(e.target.value)}
                      placeholder="Review / deployment / rollback note (optional)..."
                      className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                    />
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          void runAction(() =>
                            mutations.validate.mutateAsync(activeProposal.change_id)
                          )
                        }
                        disabled={mutations.validate.isPending}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-medium disabled:opacity-50"
                      >
                        <FlaskConical className="w-3.5 h-3.5" />
                        Validate in Sandbox
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void runAction(() =>
                            mutations.approve.mutateAsync({
                              changeId: activeProposal.change_id,
                              comment: decisionComment || undefined,
                            })
                          )
                        }
                        disabled={
                          mutations.approve.isPending ||
                          activeProposal.test_status !== "passed"
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium disabled:opacity-50"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void runAction(() =>
                            mutations.reject.mutateAsync({
                              changeId: activeProposal.change_id,
                              comment: decisionComment || undefined,
                            })
                          )
                        }
                        disabled={mutations.reject.isPending}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-medium disabled:opacity-50"
                      >
                        <X className="w-3.5 h-3.5" />
                        Reject
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void runAction(() =>
                            mutations.deploy.mutateAsync({
                              changeId: activeProposal.change_id,
                              comment: decisionComment || undefined,
                            })
                          )
                        }
                        disabled={
                          mutations.deploy.isPending ||
                          activeProposal.approval_status !== "approved" ||
                          activeProposal.deployment_status === "deployed"
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50"
                      >
                        <Rocket className="w-3.5 h-3.5" />
                        Deploy
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void runAction(() =>
                            mutations.rollback.mutateAsync({
                              changeId: activeProposal.change_id,
                              comment: decisionComment || undefined,
                            })
                          )
                        }
                        disabled={
                          mutations.rollback.isPending ||
                          activeProposal.deployment_status !== "deployed"
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white font-medium disabled:opacity-50"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                        Rollback
                      </button>
                    </div>
                  </div>
                </div>
              </SectionCard>
            )}
          </div>
        </div>
      )}

      {hasToken && activeTab === "autonomy" && (
        <SectionCard
          title="Configurable Autonomy Levels"
          subtitle="Enforces user/organization permission caps; agents cannot elevate their own autonomy"
        >
          {!autonomy ? (
            <p className="text-xs text-slate-400">Loading autonomy settings...</p>
          ) : (
            <div className="space-y-4 text-xs">
              <div className="p-3 rounded-lg bg-surface-950 border border-slate-800 text-slate-200">
                {autonomy.description}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                {[
                  [1, "Level 1 – Assisted", "Proposes plan and waits for approval before execution."],
                  [2, "Level 2 – Supervised", "Default. Runs safe internal tasks; gates consequential actions."],
                  [3, "Level 3 – Controlled Autonomous", "Plans, executes, evaluates, and recovers within budgets."],
                  [4, "Level 4 – Restricted Self-Improvement", "Admin-only. Generates & sandbox-tests proposals; deploy still gated."],
                ].map(([lvl, title, desc]) => {
                  const levelNum = lvl as number;
                  const active = autonomy.autonomy_level === levelNum;
                  const disabled = levelNum > autonomy.max_allowed_level;
                  return (
                    <button
                      key={levelNum}
                      type="button"
                      disabled={disabled || mutations.updateAutonomy.isPending}
                      onClick={() =>
                        void runAction(() =>
                          mutations.updateAutonomy.mutateAsync({
                            autonomy_level: levelNum,
                          })
                        )
                      }
                      className={`text-left p-3 rounded-xl border transition-colors ${
                        active
                          ? "bg-accent-500/15 border-accent-500/50 text-white"
                          : "bg-surface-850 border-slate-800 text-slate-300 hover:border-slate-700"
                      } disabled:opacity-40`}
                    >
                      <div className="font-semibold">{title}</div>
                      <p className="text-[11px] text-slate-400 mt-1">{desc}</p>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </SectionCard>
      )}
    </div>
  );
}
