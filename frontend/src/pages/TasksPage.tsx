import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  Inbox,
  Pause,
  Play,
  Send,
  ShieldAlert,
  Square,
  X,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import { WebSocketMonitorCard } from "@/components/monitoring/WebSocketMonitorCard";
import { WorkflowGraphVisualizer } from "@/components/monitoring/WorkflowGraphVisualizer";
import { useMonitorSocket } from "@/hooks/useMonitorSocket";
import {
  useCreateTask,
  useTaskControls,
  useTaskEventsStream,
  useTasksList,
  useWorkflowDetail,
} from "@/hooks/useTasks";

export function TasksPage() {
  const [title, setTitle] = useState("");
  const [prompt, setPrompt] = useState("");
  const [allowWebSearch, setAllowWebSearch] = useState(true);
  const [allowSandboxExec, setAllowSandboxExec] = useState(false);
  const [requireApproval, setRequireApproval] = useState(true);
  const [autonomyLevel, setAutonomyLevel] = useState<number>(2);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [approvalComment, setApprovalComment] = useState("");
  const [historyQuery, setHistoryQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(0);

  const tasksQuery = useTasksList();
  const createTask = useCreateTask();
  const workflowQuery = useWorkflowDetail(selectedTaskId);
  const controls = useTaskControls(selectedTaskId);
  const sseEvents = useTaskEventsStream(selectedTaskId);
  const ws = useMonitorSocket(true);

  const tasks = tasksQuery.data ?? [];
  useEffect(() => {
    if (!selectedTaskId && tasks.length > 0 && tasks[0]) {
      setSelectedTaskId(tasks[0].task_id);
    }
  }, [selectedTaskId, tasks]);

  const handleSubmitTask = async () => {
    if (!title.trim() || !prompt.trim()) return;
    const created = await createTask.mutateAsync({
      title: title.trim(),
      prompt: prompt.trim(),
      autonomy_level: autonomyLevel,
      permissions: {
        allow_web_search: allowWebSearch,
        allow_sandbox_exec: allowSandboxExec,
        allow_memory_read: true,
        allow_memory_write: false,
        require_approval_for_consequential: requireApproval,
      },
    });
    setSelectedTaskId(created.task_id);
    setTitle("");
    setPrompt("");
  };

  const workflow = workflowQuery.data;
  const timelineEvents =
    sseEvents.length > 0 ? sseEvents : workflow?.events ?? [];

  const status = workflow?.execution_status;
  const canPause = status === "running";
  const canResume = status === "paused";
  const canCancel =
    status === "running" ||
    status === "paused" ||
    status === "waiting_approval" ||
    status === "waiting_clarification";
  const needsApproval =
    status === "waiting_approval" || status === "waiting_clarification";

  return (
    <div className="space-y-6">
      {/* Task Submission Area */}
      <SectionCard
        title="Launch Multi-Agent Workflow"
        subtitle="Submit an objective to be analyzed, planned, executed in parallel/sequence, and verified by AgentHub"
      >
        <div className="space-y-3 text-xs">
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Task title (e.g., Compare multi-agent AI architectures and draft technical brief)"
            className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white focus:outline-none focus:border-accent-500"
          />
          <textarea
            rows={3}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe the objective, constraints, and desired deliverable..."
            className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white focus:outline-none focus:border-accent-500"
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-4 text-slate-300">
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={allowWebSearch}
                  onChange={(e) => setAllowWebSearch(e.target.checked)}
                />
                Allow Web Search
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={allowSandboxExec}
                  onChange={(e) => setAllowSandboxExec(e.target.checked)}
                />
                Allow Sandbox Exec
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={requireApproval}
                  onChange={(e) => setRequireApproval(e.target.checked)}
                />
                Require Approval for Consequential Actions
              </label>
              <label className="inline-flex items-center gap-1.5">
                Autonomy:
                <select
                  value={autonomyLevel}
                  onChange={(e) => setAutonomyLevel(Number(e.target.value))}
                  className="px-2 py-1 rounded bg-surface-950 border border-slate-700 text-white"
                >
                  <option value={1}>L1 – Assisted</option>
                  <option value={2}>L2 – Supervised (Default)</option>
                  <option value={3}>L3 – Controlled Autonomous</option>
                </select>
              </label>
            </div>
            <button
              type="button"
              onClick={() => void handleSubmitTask()}
              disabled={createTask.isPending || !title.trim() || !prompt.trim()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50"
            >
              <Send className="w-3.5 h-3.5" />
              {createTask.isPending ? "Launching..." : "Start Workflow"}
            </button>
          </div>
          {createTask.isError && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300">
              {createTask.error instanceof Error
                ? createTask.error.message
                : "Failed to launch workflow."}
            </div>
          )}
        </div>
      </SectionCard>

      {/* Main Monitor Split: Task List + Selected Workflow */}
      <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
        <SectionCard
          title="Task History"
          subtitle={`${tasks.length} recorded`}
          className="xl:col-span-1"
        >
          <div className="space-y-2 mb-3 text-xs">
            <input
              type="search"
              value={historyQuery}
              onChange={(e) => {
                setHistoryQuery(e.target.value);
                setPage(0);
              }}
              placeholder="Search tasks..."
              className="w-full px-2.5 py-1.5 rounded-lg bg-surface-950 border border-slate-800 text-white"
            />
            <select
              aria-label="Filter task status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(0);
              }}
              className="w-full px-2.5 py-1.5 rounded-lg bg-surface-950 border border-slate-800 text-slate-200"
            >
              <option value="all">All statuses</option>
              <option value="completed">Completed</option>
              <option value="running">Running</option>
              <option value="waiting_approval">Approval Required</option>
              <option value="failed">Failed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </div>
          {(() => {
            const filtered = tasks.filter((t) => {
              if (statusFilter !== "all" && t.execution_status !== statusFilter)
                return false;
              if (
                historyQuery.trim() &&
                !t.title.toLowerCase().includes(historyQuery.trim().toLowerCase())
              )
                return false;
              return true;
            });
            const pageSize = 8;
            const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
            const paged = filtered.slice(page * pageSize, (page + 1) * pageSize);

            if (filtered.length === 0) {
              return (
                <div className="py-8 text-center text-xs text-slate-400">
                  <Inbox className="w-6 h-6 text-slate-500 mx-auto mb-2" />
                  No matching tasks.
                </div>
              );
            }
            return (
              <div className="space-y-2">
                <div className="space-y-2 max-h-[460px] overflow-y-auto pr-1">
                  {paged.map((t) => (
                    <button
                      key={t.task_id}
                      type="button"
                      onClick={() => setSelectedTaskId(t.task_id)}
                      className={`w-full text-left p-3 rounded-lg border transition-colors text-xs ${
                        selectedTaskId === t.task_id
                          ? "bg-accent-500/15 border-accent-500/40 text-white"
                          : "bg-surface-850 border-slate-800 text-slate-300 hover:border-slate-700"
                      }`}
                    >
                      <div className="font-semibold truncate">{t.title}</div>
                      <div className="flex items-center justify-between mt-1.5">
                        <span className="text-[11px] font-mono text-slate-400">
                          {t.current_stage}
                        </span>
                        <StatusBadge
                          tone={
                            t.execution_status === "completed"
                              ? "success"
                              : t.execution_status === "failed"
                              ? "error"
                              : t.execution_status === "running"
                              ? "info"
                              : "warning"
                          }
                          label={t.execution_status}
                        />
                      </div>
                    </button>
                  ))}
                </div>
                {totalPages > 1 && (
                  <div className="flex items-center justify-between pt-2 text-[11px] text-slate-400">
                    <button
                      type="button"
                      disabled={page === 0}
                      onClick={() => setPage((p) => Math.max(0, p - 1))}
                      className="px-2 py-1 rounded bg-surface-850 disabled:opacity-40"
                    >
                      Prev
                    </button>
                    <span>
                      Page {page + 1} / {totalPages}
                    </span>
                    <button
                      type="button"
                      disabled={page + 1 >= totalPages}
                      onClick={() => setPage((p) => p + 1)}
                      className="px-2 py-1 rounded bg-surface-850 disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                )}
              </div>
            );
          })()}
        </SectionCard>

        <div className="xl:col-span-3 space-y-6">
          {!workflow ? (
            <SectionCard title="Task Monitor">
              <div className="py-10 text-center text-xs text-slate-400">
                Submit or select a task to inspect live workflow progress, agent
                handoffs, and verification results.
              </div>
            </SectionCard>
          ) : (
            <>
              {/* Task Controls & Approval Gate */}
              <SectionCard
                title={workflow.task_objective || workflow.original_user_request}
                subtitle={`Category: ${workflow.task_category} · Complexity: ${workflow.task_complexity} · Autonomy: L${workflow.autonomy_level ?? 2} · Reasoning Stage: ${workflow.reasoning_stage ?? workflow.current_stage} · Agents: ${workflow.assigned_agents.join(", ") || "evaluating"}`}
                actions={
                  <div className="flex flex-wrap items-center gap-2">
                    {canPause && (
                      <button
                        type="button"
                        onClick={() => controls.pause.mutate()}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/15 border border-amber-500/30 text-xs text-amber-300"
                      >
                        <Pause className="w-3.5 h-3.5" />
                        Pause
                      </button>
                    )}
                    {canResume && (
                      <button
                        type="button"
                        onClick={() => controls.resume.mutate()}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-300"
                      >
                        <Play className="w-3.5 h-3.5" />
                        Resume
                      </button>
                    )}
                    {canCancel && (
                      <button
                        type="button"
                        onClick={() => controls.cancel.mutate()}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-300"
                      >
                        <Square className="w-3.5 h-3.5" />
                        Cancel
                      </button>
                    )}
                  </div>
                }
              >
                {needsApproval && workflow.approval_request && (
                  <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-3 text-xs">
                    <div className="flex items-center gap-2 font-semibold text-amber-200">
                      <ShieldAlert className="w-4 h-4" />
                      {workflow.approval_request.kind === "clarification"
                        ? "Clarification Requested"
                        : "Human Approval Required"}
                    </div>
                    <p className="text-amber-100/90">
                      {workflow.approval_request.reason}
                    </p>
                    {workflow.approval_request.proposed_actions.length > 0 && (
                      <ul className="list-disc pl-5 text-amber-200/80 space-y-0.5">
                        {workflow.approval_request.proposed_actions.map((a) => (
                          <li key={a}>{a}</li>
                        ))}
                      </ul>
                    )}
                    <input
                      type="text"
                      value={approvalComment}
                      onChange={(e) => setApprovalComment(e.target.value)}
                      placeholder="Optional note or clarification..."
                      className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-amber-500/30 text-white"
                    />
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          controls.approve.mutate({
                            decision:
                              workflow.approval_request?.kind === "clarification"
                                ? "clarified"
                                : "approved",
                            comment: approvalComment || undefined,
                          })
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Approve / Continue
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          controls.approve.mutate({
                            decision: "rejected",
                            comment: approvalComment || undefined,
                          })
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-medium"
                      >
                        <X className="w-3.5 h-3.5" />
                        Reject
                      </button>
                    </div>
                  </div>
                )}

                {workflow.error_details.length > 0 && (
                  <div className="mt-3 p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 space-y-1">
                    <div className="font-semibold flex items-center gap-1.5">
                      <AlertTriangle className="w-4 h-4" />
                      Workflow Errors
                    </div>
                    {workflow.error_details.map((err, i) => (
                      <div key={i} className="font-mono text-[11px]">
                        {JSON.stringify(err)}
                      </div>
                    ))}
                  </div>
                )}

                {workflow.final_response && (
                  <div className="mt-4 p-4 rounded-xl bg-surface-950 border border-slate-800 space-y-2">
                    <div className="text-xs font-semibold text-emerald-300">
                      Final Response
                    </div>
                    <div className="text-xs text-slate-200 whitespace-pre-wrap leading-relaxed">
                      {workflow.final_response}
                    </div>
                  </div>
                )}

                {/* Phase 7 Autonomous Execution & Self-Evaluation Telemetry */}
                <div className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                  <div className="p-2.5 rounded-lg bg-surface-950 border border-slate-800">
                    <div className="text-slate-400 text-[11px]">Subtasks</div>
                    <div className="font-semibold text-white mt-0.5">
                      {workflow.subtasks.filter((s) => s.status === "completed").length} done ·{" "}
                      {workflow.subtasks.filter((s) => s.status === "pending" || s.status === "running").length} pending
                    </div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-surface-950 border border-slate-800">
                    <div className="text-slate-400 text-[11px]">Recovery / Replans</div>
                    <div className="font-semibold text-white mt-0.5">
                      {(workflow.recovery_attempts ?? []).length} recovery · {workflow.replan_count ?? 0} replan(s)
                    </div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-surface-950 border border-slate-800">
                    <div className="text-slate-400 text-[11px]">Duration & Tokens</div>
                    <div className="font-semibold text-white mt-0.5">
                      {workflow.resource_usage?.duration_ms ?? 0}ms · {workflow.resource_usage?.total_tokens ?? 0} tok
                    </div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-surface-950 border border-slate-800">
                    <div className="text-slate-400 text-[11px]">Self-Evaluation</div>
                    <div className="font-semibold text-white mt-0.5">
                      {workflow.evaluation_result
                        ? `${workflow.evaluation_result.evaluation_status} (${Math.round(workflow.evaluation_result.quality_score * 100)}%)`
                        : "Pending"}
                    </div>
                  </div>
                </div>
              </SectionCard>

              <WorkflowGraphVisualizer workflow={workflow} />

              {/* Subtasks & Agent Activity + Verification */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <SectionCard
                  title="Agent Activity & Subtask Outputs"
                  subtitle={`${workflow.subtasks.length} subtask(s)`}
                >
                  <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1 text-xs">
                    {workflow.subtasks.length === 0 ? (
                      <p className="text-slate-500">Waiting for Planner output...</p>
                    ) : (
                      workflow.subtasks.map((sub) => (
                        <div
                          key={sub.step_id}
                          className="p-3 rounded-lg bg-surface-850 border border-slate-800 space-y-1"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-white">
                              {sub.assigned_agent}: {sub.title}
                            </span>
                            <StatusBadge
                              tone={
                                sub.status === "completed"
                                  ? "success"
                                  : sub.status === "failed"
                                  ? "error"
                                  : "info"
                              }
                              label={sub.status}
                            />
                          </div>
                          {sub.summary && (
                            <p className="text-slate-300">{sub.summary}</p>
                          )}
                          <div className="text-[10px] font-mono text-slate-500">
                            {sub.duration_ms !== null ? `${sub.duration_ms}ms` : "pending"}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </SectionCard>

                <SectionCard
                  title="Execution Timeline & Verification"
                  subtitle={`Verification: ${
                    (workflow.verification_result?.["verification_status"] as string) ||
                    "pending"
                  }`}
                >
                  <div className="space-y-2 max-h-80 overflow-y-auto pr-1 font-mono text-[11px]">
                    {timelineEvents.length === 0 ? (
                      <p className="text-slate-500">Awaiting live SSE events...</p>
                    ) : (
                      timelineEvents.map((evt) => (
                        <div
                          key={evt.event_id}
                          className="p-2 rounded bg-surface-950 border border-slate-800/70"
                        >
                          <span className="text-cyan-400">{evt.event_type}</span>{" "}
                          <span className="text-slate-300">{evt.message}</span>
                        </div>
                      ))
                    )}
                  </div>
                </SectionCard>
              </div>
            </>
          )}
        </div>
      </div>

      <WebSocketMonitorCard
        state={ws.state}
        events={ws.events}
        onPing={ws.sendPing}
        onReconnect={ws.reconnect}
      />
    </div>
  );
}
