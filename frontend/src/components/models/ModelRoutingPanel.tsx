import { useEffect, useState } from "react";
import { KeyRound, RefreshCw, Save, ShieldCheck } from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import {
  getStoredAccessToken,
  modelService,
  setStoredAccessToken,
} from "@/services/modelService";
import type {
  AgentModelBinding,
  AvailableModel,
  ModelRoutingConfig,
  UpdateModelConfigPayload,
} from "@/types/models";

const AGENT_ROLES = [
  "manager",
  "planner",
  "research",
  "analysis",
  "coding",
  "writing",
  "verification",
  "memory",
  "tools",
] as const;

interface ModelRoutingPanelProps {
  config?: ModelRoutingConfig;
  availableModels: AvailableModel[];
  onRefreshCatalog: () => void;
  isProbingCatalog: boolean;
  onSaveConfig: (payload: UpdateModelConfigPayload) => Promise<void>;
  isSaving: boolean;
  saveStatusMessage?: string | null;
  saveErrorMessage?: string | null;
}

export function ModelRoutingPanel({
  config,
  availableModels,
  onRefreshCatalog,
  isProbingCatalog,
  onSaveConfig,
  isSaving,
  saveStatusMessage,
  saveErrorMessage,
}: ModelRoutingPanelProps) {
  const [defaultProvider, setDefaultProvider] = useState("gemini");
  const [geminiModel, setGeminiModel] = useState("");
  const [groqModel, setGroqModel] = useState("");
  const [fallbackEnabled, setFallbackEnabled] = useState(true);
  const [fallbackProvider, setFallbackProvider] = useState("groq");
  const [temperature, setTemperature] = useState(0.3);
  const [maxTokens, setMaxTokens] = useState(2048);
  const [assignments, setAssignments] = useState<Record<string, AgentModelBinding>>({});

  const [hasToken, setHasToken] = useState(() => Boolean(getStoredAccessToken()));
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [isLoggingIn, setIsLoggingIn] = useState(false);

  useEffect(() => {
    if (!config) return;
    setDefaultProvider(config.default_provider);
    setGeminiModel(config.default_models["gemini"] ?? "");
    setGroqModel(config.default_models["groq"] ?? "");
    setFallbackEnabled(config.fallback_enabled);
    setFallbackProvider(config.fallback_provider ?? "");
    setTemperature(config.default_temperature);
    setMaxTokens(config.default_max_tokens);
    setAssignments(config.agent_assignments ?? {});
  }, [config]);

  const geminiOptions = availableModels.filter((m) => m.provider === "gemini");
  const groqOptions = availableModels.filter((m) => m.provider === "groq");

  const handleLogin = async () => {
    setAuthError(null);
    setIsLoggingIn(true);
    try {
      await modelService.loginForConfig(authEmail, authPassword);
      setHasToken(true);
      setAuthPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setIsLoggingIn(false);
    }
  };

  const handleLogout = () => {
    setStoredAccessToken(null);
    setHasToken(false);
  };

  const handleSave = async () => {
    await onSaveConfig({
      default_provider: defaultProvider,
      default_models: {
        gemini: geminiModel,
        groq: groqModel,
      },
      fallback_enabled: fallbackEnabled,
      fallback_provider: fallbackEnabled && fallbackProvider ? fallbackProvider : null,
      default_temperature: temperature,
      default_max_tokens: maxTokens,
      agent_assignments: assignments,
    });
  };

  return (
    <SectionCard
      title="Dynamic Model Selection & Agent Bindings"
      subtitle="Select active provider, default models, fallback rules, generation parameters, and per-agent overrides"
      actions={
        <button
          type="button"
          onClick={onRefreshCatalog}
          disabled={isProbingCatalog}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 border border-slate-700 text-xs font-medium text-slate-200 transition-colors disabled:opacity-50"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${isProbingCatalog ? "animate-spin" : ""}`}
          />
          Discover Provider Models
        </button>
      }
    >
      <div className="space-y-5">
        {/* Operator Authorization Bar for PUT /models/config */}
        <div className="p-3.5 rounded-lg bg-surface-850 border border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs">
            <KeyRound className="w-4 h-4 text-cyan-400 shrink-0" />
            {hasToken ? (
              <span className="text-emerald-300 flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5" />
                Authenticated session token active for configuration updates.
              </span>
            ) : (
              <span className="text-slate-400">
                Configuration changes (<code>PUT /api/v1/models/config</code>) require an authenticated operator JWT.
              </span>
            )}
          </div>

          {hasToken ? (
            <button
              type="button"
              onClick={handleLogout}
              className="px-2.5 py-1 rounded bg-surface-800 hover:bg-surface-700 border border-slate-700 text-xs text-slate-300"
            >
              Sign Out Token
            </button>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="email"
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                placeholder="operator@example.com"
                className="px-2.5 py-1.5 rounded-lg bg-surface-950 border border-slate-700 text-xs text-white focus:outline-none focus:border-accent-500"
              />
              <input
                type="password"
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                placeholder="Password"
                className="px-2.5 py-1.5 rounded-lg bg-surface-950 border border-slate-700 text-xs text-white focus:outline-none focus:border-accent-500"
              />
              <button
                type="button"
                onClick={() => void handleLogin()}
                disabled={isLoggingIn || !authEmail || !authPassword}
                className="px-3 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 border border-slate-700 text-xs font-medium text-white disabled:opacity-50"
              >
                {isLoggingIn ? "Signing in..." : "Sign In"}
              </button>
            </div>
          )}
        </div>
        {authError && (
          <p className="text-xs text-rose-400">{authError}</p>
        )}

        {/* Primary / Fallback / Model / Parameter Controls */}
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 text-xs">
          <label className="space-y-1.5">
            <span className="text-slate-400 block">Default Primary Provider</span>
            <select
              value={defaultProvider}
              onChange={(e) => setDefaultProvider(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-accent-500"
            >
              <option value="gemini">Google Gemini</option>
              <option value="groq">Groq</option>
            </select>
          </label>

          <label className="space-y-1.5">
            <span className="text-slate-400 block">Gemini Model Identifier</span>
            <input
              list="gemini-models-list"
              value={geminiModel}
              onChange={(e) => setGeminiModel(e.target.value)}
              placeholder="e.g. gemini-2.5-flash"
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-slate-100 font-mono focus:outline-none focus:border-accent-500"
            />
            <datalist id="gemini-models-list">
              {geminiOptions.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.display_name}
                </option>
              ))}
            </datalist>
          </label>

          <label className="space-y-1.5">
            <span className="text-slate-400 block">Groq Model Identifier</span>
            <input
              list="groq-models-list"
              value={groqModel}
              onChange={(e) => setGroqModel(e.target.value)}
              placeholder="e.g. llama-3.3-70b-versatile"
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-slate-100 font-mono focus:outline-none focus:border-accent-500"
            />
            <datalist id="groq-models-list">
              {groqOptions.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.display_name}
                </option>
              ))}
            </datalist>
          </label>

          <div className="space-y-1.5">
            <span className="text-slate-400 block">Approved Fallback Policy</span>
            <div className="flex items-center gap-3 pt-1">
              <label className="inline-flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={fallbackEnabled}
                  onChange={(e) => setFallbackEnabled(e.target.checked)}
                  className="rounded border-slate-700 bg-surface-950 text-accent-500"
                />
                <span className="text-slate-200">Enable controlled fallback</span>
              </label>
              <select
                value={fallbackProvider}
                disabled={!fallbackEnabled}
                onChange={(e) => setFallbackProvider(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-surface-950 border border-slate-700 text-slate-100 disabled:opacity-40"
              >
                <option value="">None</option>
                <option value="gemini">Google Gemini</option>
                <option value="groq">Groq</option>
              </select>
            </div>
          </div>

          <label className="space-y-1.5">
            <span className="text-slate-400 block">
              Default Temperature ({temperature.toFixed(2)})
            </span>
            <input
              type="range"
              min={0}
              max={1.5}
              step={0.05}
              value={temperature}
              onChange={(e) => setTemperature(Number(e.target.value))}
              className="w-full accent-accent-500"
            />
          </label>

          <label className="space-y-1.5">
            <span className="text-slate-400 block">Default Max Output Tokens</span>
            <input
              type="number"
              min={64}
              max={32768}
              value={maxTokens}
              onChange={(e) => setMaxTokens(Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-slate-100 font-mono focus:outline-none focus:border-accent-500"
            />
          </label>
        </div>

        {/* Agent Model Assignment Table */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Future Agent Model Assignments
            </h3>
            <StatusBadge tone="info" label="9 Agent Roles" />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {AGENT_ROLES.map((slug) => {
              const binding = assignments[slug] ?? {
                provider: defaultProvider,
                model: "",
              };
              return (
                <div
                  key={slug}
                  className="p-2.5 rounded-lg bg-surface-850 border border-slate-800 flex items-center justify-between gap-2 text-xs"
                >
                  <span className="font-mono text-slate-200 capitalize">
                    {slug}
                  </span>
                  <select
                    value={binding.provider}
                    onChange={(e) =>
                      setAssignments((prev) => ({
                        ...prev,
                        [slug]: {
                          ...binding,
                          provider: e.target.value,
                        },
                      }))
                    }
                    className="px-2 py-1 rounded bg-surface-950 border border-slate-700 text-slate-200"
                  >
                    <option value="gemini">gemini</option>
                    <option value="groq">groq</option>
                  </select>
                </div>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800">
          <div className="text-xs">
            {saveStatusMessage && (
              <span className="text-emerald-400">{saveStatusMessage}</span>
            )}
            {saveErrorMessage && (
              <span className="text-rose-400">{saveErrorMessage}</span>
            )}
          </div>
          <button
            type="button"
            onClick={() => void handleSave()}
            disabled={isSaving}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white text-xs font-medium transition-colors disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            {isSaving ? "Saving Configuration..." : "Save Routing Configuration"}
          </button>
        </div>
      </div>
    </SectionCard>
  );
}
