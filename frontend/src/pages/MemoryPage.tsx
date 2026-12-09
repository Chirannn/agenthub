import { useState } from "react";
import {
  BrainCircuit,
  Check,
  Database,
  Edit3,
  Inbox,
  KeyRound,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import {
  useConversationsList,
  useMemoriesList,
  useMemoryMutations,
  useMemoryPreferences,
  useMemoryStats,
} from "@/hooks/useMemory";
import { useSystemStatus } from "@/hooks/useSystemStatus";
import {
  getStoredAccessToken,
  modelService,
  setStoredAccessToken,
} from "@/services/modelService";
import type {
  MemoryCategory,
  MemoryItem,
  RetentionPolicy,
  RetentionStatus,
} from "@/types/memory";

export function MemoryPage() {
  const { data: sys } = useSystemStatus(false);
  const db = sys?.infrastructure.database;

  const [hasToken, setHasToken] = useState(() => Boolean(getStoredAccessToken()));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [categoryFilter, setCategoryFilter] = useState<MemoryCategory | "">("");
  const [statusFilter, setStatusFilter] = useState<RetentionStatus | "">("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<MemoryItem[] | null>(null);
  const [searchModeUsed, setSearchModeUsed] = useState<string | null>(null);

  const [newContent, setNewContent] = useState("");
  const [newCategory, setNewCategory] = useState<MemoryCategory>("long_term");
  const [newProjectKey, setNewProjectKey] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState("");

  const statsQuery = useMemoryStats(hasToken);
  const listQuery = useMemoriesList({
    memory_type: categoryFilter || undefined,
    retention_status: statusFilter || undefined,
  });
  const prefsQuery = useMemoryPreferences();
  const convsQuery = useConversationsList();
  const mutations = useMemoryMutations();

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

  const handleSearch = async () => {
    if (!searchQuery.trim()) {
      setSearchResults(null);
      setSearchModeUsed(null);
      return;
    }
    const res = await mutations.search.mutateAsync({
      query: searchQuery.trim(),
      mode: "hybrid",
      memory_types: categoryFilter ? [categoryFilter] : undefined,
      include_outdated: statusFilter === "outdated" || statusFilter === "superseded",
    });
    setSearchResults(res.results);
    setSearchModeUsed(res.mode_used);
  };

  const handleCreate = async () => {
    if (!newContent.trim()) return;
    await mutations.create.mutateAsync({
      content: newContent.trim(),
      memory_type: newCategory,
      project_key: newProjectKey.trim() || undefined,
      policy_approved: true,
    });
    setNewContent("");
    setNewProjectKey("");
  };

  const handleSaveEdit = async (id: string) => {
    if (!editingText.trim()) return;
    await mutations.update.mutateAsync({
      id,
      payload: { content: editingText.trim() },
    });
    setEditingId(null);
    setEditingText("");
  };

  const displayedMemories = searchResults ?? listQuery.data ?? [];
  const stats = statsQuery.data;
  const prefs = prefsQuery.data;

  return (
    <div className="space-y-6">
      {/* Vector Infrastructure & Privacy Gate */}
      <SectionCard
        title="Memory & Context Intelligence Center"
        subtitle="User-isolated multi-category memory backed by SQLite + local semantic retrieval"
        actions={
          <StatusBadge
            tone={db?.local_semantic_retrieval ? "success" : "warning"}
            label={
              db?.local_semantic_retrieval
                ? "Local Semantic Active"
                : "Lexical Fallback"
            }
          />
        }
      >
        {!hasToken ? (
          <div className="p-4 rounded-xl bg-surface-850 border border-slate-800 space-y-3 text-xs">
            <div className="flex items-center gap-2 text-slate-200 font-medium">
              <KeyRound className="w-4 h-4 text-cyan-400" />
              Sign in to access your isolated Memory Center
            </div>
            <p className="text-slate-400">
              All Memory and Conversation endpoints strictly enforce user-level
              authentication and ownership.
            </p>
            <div className="flex flex-wrap gap-2">
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Email"
                className="px-3 py-1.5 rounded-lg bg-surface-950 border border-slate-700 text-white"
              />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                className="px-3 py-1.5 rounded-lg bg-surface-950 border border-slate-700 text-white"
              />
              <button
                type="button"
                onClick={() => void handleLogin()}
                disabled={!email || !password}
                className="px-3 py-1.5 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50"
              >
                Sign In
              </button>
            </div>
            {authError && <p className="text-rose-400">{authError}</p>}
          </div>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
              {[
                { label: "Total Memories", value: stats?.total_memories ?? 0 },
                { label: "Short-Term", value: stats?.by_category["short_term"] ?? 0 },
                { label: "Long-Term", value: stats?.by_category["long_term"] ?? 0 },
                { label: "Episodic", value: stats?.by_category["episodic"] ?? 0 },
                { label: "Semantic", value: stats?.by_category["semantic"] ?? 0 },
                { label: "Working", value: stats?.by_category["working"] ?? 0 },
              ].map((kpi) => (
                <div
                  key={kpi.label}
                  className="p-3 rounded-lg bg-surface-850 border border-slate-800"
                >
                  <span className="text-slate-400 block">{kpi.label}</span>
                  <span className="text-lg font-semibold text-white font-mono">
                    {kpi.value}
                  </span>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-lg bg-surface-850 border border-slate-800 text-xs">
              <div className="flex flex-wrap items-center gap-4 text-slate-300">
                <label className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={prefs?.memory_enabled ?? true}
                    onChange={(e) =>
                      prefs &&
                      mutations.updatePreferences.mutate({
                        ...prefs,
                        memory_enabled: e.target.checked,
                      })
                    }
                  />
                  Memory Ingestion Enabled
                </label>
                <label className="inline-flex items-center gap-2">
                  <span className="text-slate-400">Default Retention:</span>
                  <select
                    value={prefs?.default_retention_policy ?? "standard"}
                    onChange={(e) =>
                      prefs &&
                      mutations.updatePreferences.mutate({
                        ...prefs,
                        default_retention_policy: e.target.value as RetentionPolicy,
                      })
                    }
                    className="px-2 py-1 rounded bg-surface-950 border border-slate-700 text-white"
                  >
                    <option value="ephemeral">ephemeral</option>
                    <option value="standard">standard</option>
                    <option value="long_lived">long_lived</option>
                    <option value="pinned">pinned</option>
                  </select>
                </label>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-slate-400 flex items-center gap-1.5">
                  <Database className="w-3.5 h-3.5 text-cyan-400" />
                  Embeddings:{" "}
                  {stats?.embedding_provider_configured
                    ? `${stats.with_embeddings} vectorized`
                    : "Keyword fallback active"}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setStoredAccessToken(null);
                    setHasToken(false);
                  }}
                  className="px-2.5 py-1 rounded bg-surface-800 border border-slate-700 text-slate-300"
                >
                  Sign Out
                </button>
              </div>
            </div>
          </div>
        )}
      </SectionCard>

      {hasToken && (
        <>
          {/* Add Approved Memory + Search Explorer */}
          <SectionCard
            title="Memory Explorer & Semantic Search"
            subtitle={
              searchModeUsed
                ? `Search mode: ${searchModeUsed}`
                : "Browse, search, correct, or remove stored memories"
            }
          >
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-1 md:grid-cols-4 gap-2">
                <input
                  type="text"
                  value={newContent}
                  onChange={(e) => setNewContent(e.target.value)}
                  placeholder="Store an approved preference, fact, or project convention..."
                  className="md:col-span-2 px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                />
                <select
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value as MemoryCategory)}
                  className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                >
                  <option value="long_term">long_term</option>
                  <option value="semantic">semantic</option>
                  <option value="episodic">episodic</option>
                  <option value="short_term">short_term</option>
                  <option value="working">working</option>
                </select>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={newProjectKey}
                    onChange={(e) => setNewProjectKey(e.target.value)}
                    placeholder="Project key (optional)"
                    className="flex-1 px-2.5 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                  />
                  <button
                    type="button"
                    onClick={() => void handleCreate()}
                    disabled={mutations.create.isPending || !newContent.trim()}
                    className="inline-flex items-center gap-1 px-3 py-2 rounded-lg bg-accent-500 hover:bg-accent-400 text-white font-medium disabled:opacity-50"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    Store
                  </button>
                </div>
              </div>
              {mutations.create.isError && (
                <p className="text-rose-400">
                  {mutations.create.error instanceof Error
                    ? mutations.create.error.message
                    : "Failed to store memory."}
                </p>
              )}

              <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-800">
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Semantic or keyword search..."
                  className="flex-1 min-w-[200px] px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                />
                <select
                  value={categoryFilter}
                  onChange={(e) =>
                    setCategoryFilter(e.target.value as MemoryCategory | "")
                  }
                  className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                >
                  <option value="">All Categories</option>
                  <option value="short_term">short_term</option>
                  <option value="long_term">long_term</option>
                  <option value="episodic">episodic</option>
                  <option value="semantic">semantic</option>
                  <option value="working">working</option>
                </select>
                <select
                  value={statusFilter}
                  onChange={(e) =>
                    setStatusFilter(e.target.value as RetentionStatus | "")
                  }
                  className="px-3 py-2 rounded-lg bg-surface-950 border border-slate-700 text-white"
                >
                  <option value="">Active & All</option>
                  <option value="active">active</option>
                  <option value="outdated">outdated</option>
                  <option value="superseded">superseded</option>
                </select>
                <button
                  type="button"
                  onClick={() => void handleSearch()}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-surface-800 hover:bg-surface-700 border border-slate-700 text-white"
                >
                  <Search className="w-3.5 h-3.5" />
                  Search
                </button>
              </div>

              {displayedMemories.length === 0 ? (
                <div className="py-8 text-center rounded-lg border border-dashed border-slate-800 bg-surface-850/40 text-slate-400">
                  <Inbox className="w-6 h-6 text-slate-500 mx-auto mb-2" />
                  No memories found matching current filters.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {displayedMemories.map((mem) => (
                    <div
                      key={mem.id}
                      className="p-3.5 rounded-lg bg-surface-850 border border-slate-800 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <StatusBadge tone="info" label={mem.memory_type} />
                          <StatusBadge
                            tone={
                              mem.retention_status === "active"
                                ? "success"
                                : "warning"
                            }
                            label={mem.retention_status}
                          />
                          {mem.project_key && (
                            <span className="font-mono text-[11px] text-cyan-300">
                              project:{mem.project_key}
                            </span>
                          )}
                          <span className="text-[11px] text-slate-500">
                            source: {mem.source} · imp: {mem.importance_score}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingId(mem.id);
                              setEditingText(mem.content);
                            }}
                            className="p-1.5 rounded bg-surface-800 hover:bg-surface-700 text-slate-300"
                            title="Edit memory"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              mutations.feedback.mutate({
                                memory_id: mem.id,
                                helpful: false,
                                mark_outdated: true,
                              })
                            }
                            className="px-2 py-1 rounded bg-surface-800 hover:bg-surface-700 text-[11px] text-amber-300"
                          >
                            Mark Outdated
                          </button>
                          <button
                            type="button"
                            onClick={() => mutations.remove.mutate(mem.id)}
                            className="p-1.5 rounded bg-surface-800 hover:bg-rose-500/20 text-rose-400"
                            title="Delete memory"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>

                      {editingId === mem.id ? (
                        <div className="flex gap-2">
                          <input
                            type="text"
                            value={editingText}
                            onChange={(e) => setEditingText(e.target.value)}
                            className="flex-1 px-2.5 py-1.5 rounded bg-surface-950 border border-slate-700 text-white"
                          />
                          <button
                            type="button"
                            onClick={() => void handleSaveEdit(mem.id)}
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-emerald-600 text-white"
                          >
                            <Check className="w-3.5 h-3.5" />
                            Save
                          </button>
                        </div>
                      ) : (
                        <p className="text-slate-200 leading-relaxed">
                          {mem.content}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </SectionCard>

          {/* Conversation History & Incremental Summaries */}
          <SectionCard
            title="Conversation Summaries"
            subtitle="Incremental summaries preserving constraints, decisions, and open questions"
          >
            {(convsQuery.data ?? []).length === 0 ? (
              <div className="py-6 text-center text-xs text-slate-400">
                <BrainCircuit className="w-6 h-6 text-slate-500 mx-auto mb-2" />
                No conversation summaries recorded yet.
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                {(convsQuery.data ?? []).map((conv) => (
                  <div
                    key={conv.conversation_id}
                    className="p-3.5 rounded-lg bg-surface-850 border border-slate-800 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-white">
                        {conv.title} ({conv.message_count} msgs)
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          mutations.summarizeConversation.mutate(
                            conv.conversation_id
                          )
                        }
                        className="px-2.5 py-1 rounded bg-accent-500/20 border border-accent-500/30 text-accent-300"
                      >
                        Update Summary
                      </button>
                    </div>
                    <p className="text-slate-300">
                      {conv.summary || "Not yet summarized."}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </SectionCard>
        </>
      )}
    </div>
  );
}
