import { ArrowRight, CheckCircle2, Clock, GitBranch, Loader2, XCircle } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge, type BadgeTone } from "@/components/common/StatusBadge";
import type { SubtaskItem, WorkflowDetail } from "@/types/tasks";

interface WorkflowGraphVisualizerProps {
  workflow: WorkflowDetail;
}

const STAGE_ORDER = [
  { key: "manager_analysis", label: "Manager Analysis" },
  { key: "planning", label: "Planner DAG" },
  { key: "plan_validation", label: "Plan Validation" },
  { key: "execution", label: "Agent Dispatch" },
  { key: "aggregation", label: "Aggregation" },
  { key: "verification", label: "Verification" },
  { key: "completed", label: "Final Synthesis" },
];

function nodeStyle(status: string): { border: string; tone: BadgeTone } {
  switch (status) {
    case "completed":
      return { border: "border-emerald-500/40 bg-emerald-500/5", tone: "success" };
    case "running":
      return { border: "border-cyan-500/50 bg-cyan-500/10", tone: "info" };
    case "failed":
    case "blocked":
      return { border: "border-rose-500/40 bg-rose-500/5", tone: "error" };
    case "cancelled":
      return { border: "border-amber-500/40 bg-amber-500/5", tone: "warning" };
    default:
      return { border: "border-slate-800 bg-surface-850", tone: "neutral" };
  }
}

export function WorkflowGraphVisualizer({ workflow }: WorkflowGraphVisualizerProps) {
  const currentIdx = STAGE_ORDER.findIndex((s) => s.key === workflow.current_stage);
  const subtasks = workflow.subtasks ?? [];

  // Group subtasks by parallel_group for branch visualization
  const grouped = new Map<number, SubtaskItem[]>();
  for (const sub of subtasks) {
    const grp = sub.parallel_group || 1;
    const list = grouped.get(grp) ?? [];
    list.push(sub);
    grouped.set(grp, list);
  }
  const sortedGroups = Array.from(grouped.entries()).sort((a, b) => a[0] - b[0]);

  return (
    <SectionCard
      title="LangGraph Workflow Execution Graph"
      subtitle={`Stage: ${workflow.current_stage} · Correlation: ${workflow.correlation_id.slice(0, 8)}`}
      actions={
        <StatusBadge
          tone={
            workflow.execution_status === "completed"
              ? "success"
              : workflow.execution_status === "failed"
              ? "error"
              : workflow.execution_status.startsWith("waiting") || workflow.execution_status === "paused"
              ? "warning"
              : "info"
          }
          label={workflow.execution_status.toUpperCase()}
          pulse={workflow.execution_status === "running"}
        />
      }
    >
      <div className="space-y-5">
        {/* Top Pipeline Stage Flow */}
        <div className="flex flex-wrap items-center gap-2">
          {STAGE_ORDER.map((stage, idx) => {
            const isDone =
              workflow.execution_status === "completed" ||
              (currentIdx !== -1 && idx < currentIdx);
            const isActive = stage.key === workflow.current_stage && workflow.execution_status === "running";
            return (
              <div key={stage.key} className="flex items-center gap-2">
                <div
                  className={`px-3 py-1.5 rounded-lg border text-xs font-medium flex items-center gap-1.5 ${
                    isDone
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                      : isActive
                      ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-200"
                      : "border-slate-800 bg-surface-850 text-slate-400"
                  }`}
                >
                  {isDone ? (
                    <CheckCircle2 className="w-3.5 h-3.5" />
                  ) : isActive ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Clock className="w-3.5 h-3.5" />
                  )}
                  {stage.label}
                </div>
                {idx < STAGE_ORDER.length - 1 && (
                  <ArrowRight className="w-3.5 h-3.5 text-slate-600" />
                )}
              </div>
            );
          })}
        </div>

        {/* Parallel / Sequential Subtask DAG Waves */}
        {sortedGroups.length > 0 && (
          <div className="space-y-3">
            <div className="text-xs font-medium text-slate-400 flex items-center gap-1.5">
              <GitBranch className="w-3.5 h-3.5 text-accent-400" />
              Subtask Execution Waves & Dependencies
            </div>
            <div className="space-y-3">
              {sortedGroups.map(([groupNum, items]) => (
                <div
                  key={groupNum}
                  className="p-3 rounded-xl bg-surface-950 border border-slate-800/90 space-y-2"
                >
                  <div className="text-[11px] font-mono text-slate-400">
                    Wave #{groupNum} {items.length > 1 ? "(Parallel Branch)" : "(Sequential Step)"}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                    {items.map((sub) => {
                      const style = nodeStyle(sub.status);
                      return (
                        <div
                          key={sub.step_id}
                          className={`p-3 rounded-lg border ${style.border} space-y-1.5`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-white truncate">
                              {sub.title}
                            </span>
                            <StatusBadge tone={style.tone} label={sub.status} />
                          </div>
                          <div className="text-[11px] font-mono text-cyan-300">
                            agent: {sub.assigned_agent} · id: {sub.step_id}
                          </div>
                          {sub.depends_on.length > 0 && (
                            <div className="text-[10px] text-slate-400">
                              depends_on: {sub.depends_on.join(", ")}
                            </div>
                          )}
                          {sub.error && (
                            <div className="text-[11px] text-rose-300 flex items-start gap-1">
                              <XCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                              <span className="truncate">{sub.error}</span>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </SectionCard>
  );
}
