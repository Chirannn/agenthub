import { useState } from "react";
import { AlertCircle, ArrowRightLeft, Play, SquareTerminal, StopCircle } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import type { StreamState } from "@/hooks/useModels";
import type { StreamRequestPayload } from "@/types/models";

interface StreamingPlaygroundCardProps {
  streamState: StreamState;
  defaultProvider: string;
  onStartStream: (payload: StreamRequestPayload) => Promise<void>;
  onCancelStream: () => void;
}

export function StreamingPlaygroundCard({
  streamState,
  defaultProvider,
  onStartStream,
  onCancelStream,
}: StreamingPlaygroundCardProps) {
  const [provider, setProvider] = useState<string>("");
  const [modelOverride, setModelOverride] = useState("");
  const [systemInstruction, setSystemInstruction] = useState("");
  const [prompt, setPrompt] = useState("");
  const [allowFallback, setAllowFallback] = useState(true);

  const handleRun = async () => {
    if (!prompt.trim()) return;
    await onStartStream({
      messages: [{ role: "user", content: prompt.trim() }],
      provider: provider || undefined,
      model: modelOverride.trim() || undefined,
      system_instruction: systemInstruction.trim() || undefined,
      allow_fallback: allowFallback,
    });
  };

  return (
    <SectionCard
      title="Live Cloud AI Streaming Console (SSE)"
      subtitle="Tests progressive Server-Sent Events delivery, token tracking, cancellation, and controlled fallback"
      actions={
        streamState.isStreaming ? (
          <StatusBadge tone="info" label="Streaming..." pulse />
        ) : (
          <StatusBadge
            tone="neutral"
            label={`Default: ${defaultProvider}`}
          />
        )
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <label className="space-y-1">
            <span className="text-slate-400 block">Provider Override</span>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-slate-100"
            >
              <option value="">Use Default ({defaultProvider})</option>
              <option value="gemini">Google Gemini</option>
              <option value="groq">Groq</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-slate-400 block">Model Override (optional)</span>
            <input
              type="text"
              value={modelOverride}
              onChange={(e) => setModelOverride(e.target.value)}
              placeholder="Uses configured active model"
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-slate-100 font-mono"
            />
          </label>
          <div className="flex items-end pb-2">
            <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={allowFallback}
                onChange={(e) => setAllowFallback(e.target.checked)}
                className="rounded border-slate-700 bg-surface-950 text-accent-500"
              />
              Allow controlled provider fallback
            </label>
          </div>
        </div>

        <input
          type="text"
          value={systemInstruction}
          onChange={(e) => setSystemInstruction(e.target.value)}
          placeholder="Optional system instruction..."
          className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-xs text-slate-100"
        />

        <div className="flex flex-col sm:flex-row gap-2">
          <textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Enter a prompt to test live streaming from Gemini or Groq..."
            className="flex-1 px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-accent-500"
          />
          <div className="flex sm:flex-col gap-2 shrink-0">
            <button
              type="button"
              onClick={() => void handleRun()}
              disabled={streamState.isStreaming || !prompt.trim()}
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white text-xs font-medium disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              Stream
            </button>
            {streamState.isStreaming && (
              <button
                type="button"
                onClick={onCancelStream}
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-300 text-xs font-medium"
              >
                <StopCircle className="w-3.5 h-3.5" />
                Cancel
              </button>
            )}
          </div>
        </div>

        {streamState.fallbackNotice && (
          <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-300 flex items-center gap-2">
            <ArrowRightLeft className="w-4 h-4 shrink-0" />
            <span>{streamState.fallbackNotice}</span>
          </div>
        )}

        {streamState.error && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{streamState.error}</span>
          </div>
        )}

        <div className="rounded-xl bg-surface-950 border border-slate-800 p-4 min-h-[120px]">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-2 border-b border-slate-800/80 text-[11px] text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-mono">
              <SquareTerminal className="w-3.5 h-3.5 text-cyan-400" />
              {streamState.activeProvider
                ? `${streamState.activeProvider} / ${streamState.activeModel || "default"}`
                : "Awaiting prompt"}
            </span>
            {streamState.usage && (
              <span className="font-mono text-slate-300">
                tokens: {streamState.usage.prompt_tokens} in /{" "}
                {streamState.usage.completion_tokens} out (
                {streamState.usage.total_tokens} total)
                {streamState.latencyMs !== null && ` · ${streamState.latencyMs}ms`}
              </span>
            )}
          </div>
          <div className="text-xs text-slate-200 whitespace-pre-wrap leading-relaxed">
            {streamState.output || (
              <span className="text-slate-500">
                Progressive streamed output will render here token-by-token.
              </span>
            )}
          </div>
        </div>
      </div>
    </SectionCard>
  );
}
