import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Play, Save, ShieldCheck } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import {
  useAgentCapabilities,
  useAgentCommunicationLogs,
  useAgentDetail,
  useAgentExecutionLogs,
  useExecuteAgent,
  useUpdateAgentConfig,
} from "@/hooks/useAgents";

export function AgentDetailPage() {
  const { agentId = "" } = useParams();
  const detailQuery = useAgentDetail(agentId);
  const capsQuery = useAgentCapabilities(agentId);
  const execLogsQuery = useAgentExecutionLogs(agentId);
  const commLogsQuery = useAgentCommunicationLogs(agentId);
  const updateConfig = useUpdateAgentConfig(agentId);
  const executeAgent = useExecuteAgent(agentId);

  const [enabled, setEnabled] = useState(true);
  const [provider, setProvider] = useState("gemini");
  const [model, setModel] = useState("");
  const [temperature, setTemperature] = useState(0.3);
  const [maxTokens, setMaxTokens] = useState(2048);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [prompt, setPrompt] = useState("");
  const [allowWebSearch, setAllowWebSearch] = useState(true);
  const [allowSandboxExec, setAllowSandboxExec] = useState(false);
  const [allowMemoryWrite, setAllowMemoryWrite] = useState(false);

  const agent = detailQuery.data;

  useEffect(() => {
    if (!agent) return;
    setEnabled(agent.enabled);
    setProvider(agent.assigned_provider || "gemini");
    setModel(agent.assigned_model || "");
    setTemperature(agent.temperature);
    setMaxTokens(agent.max_tokens);
  }, [agent]);

  const handleSaveConfig = async () => {
    setSaveMessage(null);
    setSaveError(null);
    try {
      await updateConfig.mutateAsync({
        enabled,
        provider,
        model: model.trim() || null,
        temperature,
        max_tokens: maxTokens,
      });
      setSaveMessage("Agent configuration updated.");
    } catch (err) {
      setSaveError(
        err instanceof Error ? err.message : "Failed to update agent config."
      );
    }
  };

  const handleRunAgent = async () => {
    if (!prompt.trim()) return;
    const payload: Record<string, unknown> = { prompt: prompt.trim() };
    if (agentId === "coding" && allowSandboxExec) {
      payload["run_in_sandbox"] = true;
    }
    if (agentId === "memory" && allowMemoryWrite) {
      payload["action"] = "store";
      payload["policy_approved"] = true;
    }
    if (agentId === "tools") {
      payload["action"] = "discover";
    }
    await executeAgent.mutateAsync({
      payload,
      permissions: {
        allow_web_search: allowWebSearch,
        allow_sandbox_exec: allowSandboxExec,
        allow_memory_read: true,
        allow_memory_write: allowMemoryWrite,
      },
    });
  };

  if (detailQuery.isLoading) {
    return (
      <div className="h-64 rounded-xl bg-surface-900 border border-slate-800 animate-pulse" />
    );
  }

  if (detailQuery.isError || !agent) {
    return (
      <SectionCard title="Agent Not Found">
        <p className="text-xs text-rose-300 mb-4">
          Could not load agent '{agentId}'.
        </p>
        <Link
          to="/agents"
          className="inline-flex items-center gap-1.5 text-xs text-accent-300 hover:underline"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back to Agent Manager
        </Link>
      </SectionCard>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <Link
          to="/agents"
          className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-white"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back to Agent Manager
        </Link>
        <StatusBadge
          tone={agent.enabled ? "success" : "neutral"}
          label={agent.enabled ? agent.status : "DISABLED"}
        />
      </div>

      <SectionCard
        title={`${agent.name} (${agent.slug})`}
        subtitle={agent.role}
      >
        <div className="space-y-4 text-xs">
          <p className="text-slate-300 leading-relaxed">{agent.description}</p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="p-3.5 rounded-lg bg-surface-850 border border-slate-800">
              <div className="font-semibold text-white mb-2">Capabilities</div>
              <div className="flex flex-wrap gap-1.5">
                {agent.capabilities.map((c) => (
                  <span
                    key={c}
                    className="px-2 py-0.5 rounded bg-surface-950 border border-slate-800 font-mono text-[11px] text-cyan-300"
                  >
                    {c}
                  </span>
                ))}
              </div>
            </div>
            <div className="p-3.5 rounded-lg bg-surface-850 border border-slate-800">
              <div className="font-semibold text-white mb-2 flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
                Permission Boundaries
              </div>
              <ul className="space-y-1 text-slate-400">
                {agent.permission_boundaries.map((b) => (
                  <li key={b}>• {b}</li>
                ))}
              </ul>
            </div>
          </div>
          {capsQuery.data && (
            <details className="p-3 rounded-lg bg-surface-950 border border-slate-800">
              <summary className="cursor-pointer font-mono text-slate-300">
                Inspect Input & Output JSON Schemas
              </summary>
              <pre className="mt-2 text-[11px] text-slate-400 overflow-x-auto">
                {JSON.stringify(
                  {
                    input_schema: capsQuery.data.input_schema,
                    output_schema: capsQuery.data.output_schema,
                  },
                  null,
                  2
                )}
              </pre>
            </details>
          )}
        </div>
      </SectionCard>

      <SectionCard
        title="Agent Configuration & Model Assignment"
        subtitle="Requires authenticated operator JWT (sign in via Model Center)"
      >
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <label className="flex items-center gap-2 pt-5">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
              className="rounded border-slate-700 bg-surface-950 text-accent-500"
            />
            <span className="text-slate-200">Agent Enabled</span>
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Assigned Provider</span>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
            >
              <option value="gemini">gemini</option>
              <option value="groq">groq</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Model Override</span>
            <input
              type="text"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="Uses provider default"
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white font-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">
              Temperature ({temperature.toFixed(2)})
            </span>
            <input
              type="number"
              min={0}
              max={2}
              step={0.05}
              value={temperature}
              onChange={(e) => setTemperature(Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white font-mono"
            />
          </label>
        </div>
        <div className="mt-4 flex items-center justify-between gap-3 text-xs">
          <div>
            {saveMessage && <span className="text-emerald-400">{saveMessage}</span>}
            {saveError && <span className="text-rose-400">{saveError}</span>}
          </div>
          <button
            type="button"
            onClick={() => void handleSaveConfig()}
            disabled={updateConfig.isPending}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            Save Agent Config
          </button>
        </div>
      </SectionCard>

      <SectionCard
        title="Execute Agent"
        subtitle="Runs real AI-powered agent logic through BaseAgent lifecycle & AIModelManager"
      >
        <div className="space-y-3 text-xs">
          <div className="flex flex-wrap gap-4 text-slate-300">
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={allowWebSearch}
                onChange={(e) => setAllowWebSearch(e.target.checked)}
              />
              allow_web_search
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={allowSandboxExec}
                onChange={(e) => setAllowSandboxExec(e.target.checked)}
              />
              allow_sandbox_exec
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={allowMemoryWrite}
                onChange={(e) => setAllowMemoryWrite(e.target.checked)}
              />
              allow_memory_write
            </label>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <textarea
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder={`Enter task input for ${agent.name}...`}
              className="flex-1 px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
            />
            <button
              type="button"
              onClick={() => void handleRunAgent()}
              disabled={executeAgent.isPending || !prompt.trim()}
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50 shrink-0"
            >
              <Play className="w-3.5 h-3.5" />
              {executeAgent.isPending ? "Running..." : "Execute"}
            </button>
          </div>
          {executeAgent.isError && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300">
              {executeAgent.error instanceof Error
                ? executeAgent.error.message
                : "Execution failed."}
            </div>
          )}
          {executeAgent.data && (
            <pre className="p-4 rounded-lg bg-surface-950 border border-slate-800 text-[11px] font-mono text-slate-200 overflow-x-auto">
              {JSON.stringify(executeAgent.data, null, 2)}
            </pre>
          )}
        </div>
      </SectionCard>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <SectionCard title="Agent Execution History">
          <div className="space-y-2 text-xs">
            {(execLogsQuery.data ?? []).length === 0 ? (
              <p className="text-slate-500">No executions recorded for this agent.</p>
            ) : (
              (execLogsQuery.data ?? []).map((row) => (
                <div
                  key={row.execution_id}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between"
                >
                  <span className="font-mono text-slate-300">
                    {row.execution_id.slice(0, 8)} · {row.duration_ms}ms
                  </span>
                  <StatusBadge
                    tone={row.status === "COMPLETED" ? "success" : "error"}
                    label={row.status}
                  />
                </div>
              ))
            )}
          </div>
        </SectionCard>

        <SectionCard title="Agent Communication Logs">
          <div className="space-y-2 text-xs">
            {(commLogsQuery.data ?? []).length === 0 ? (
              <p className="text-slate-500">No messages recorded for this agent.</p>
            ) : (
              (commLogsQuery.data ?? []).map((m) => (
                <div
                  key={m.message_id}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800 font-mono text-slate-300"
                >
                  {m.sender_agent} → {m.receiver_agent} ({m.message_type})
                </div>
              ))
            )}
          </div>
        </SectionCard>
      </div>
    </div>
  );
}
