import { useState } from "react";
import {
  Activity,
  Check,
  KeyRound,
  Link2,
  Play,
  Plug,
  Power,
  RefreshCw,
  Server,
  ShieldAlert,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { SectionCard } from "@/components/common/SectionCard";
import { StatusBadge } from "@/components/common/StatusBadge";
import {
  useIntegrationsList,
  useMCPServersList,
  useToolApprovals,
  useToolCategories,
  useToolExecutions,
  useToolMutations,
  useToolsList,
} from "@/hooks/useTools";
import {
  getStoredAccessToken,
  modelService,
  setStoredAccessToken,
} from "@/services/modelService";
import type { ToolDescriptor } from "@/types/tools";

type TabId = "catalog" | "integrations" | "mcp" | "history" | "approvals";

const DEFAULT_ARGS_BY_TOOL: Record<string, string> = {
  calculator: JSON.stringify({ expression: "(12 + 8) * 3" }, null, 2),
  data_analysis: JSON.stringify({ values: [12, 18, 24, 30] }, null, 2),
  workspace_files: JSON.stringify({ action: "list", path: "." }, null, 2),
  document_processing: JSON.stringify(
    { format: "txt", content: "AgentHub Phase 6 verification text." },
    null,
    2
  ),
  code_analyze: JSON.stringify(
    { code: "def add(a: int, b: int) -> int:\n    return a + b\n" },
    null,
    2
  ),
  productivity_action: JSON.stringify({ action: "list_notes" }, null, 2),
  web_search: JSON.stringify({ query: "FastAPI documentation", max_results: 3 }, null, 2),
  browser_navigate: JSON.stringify(
    { url: "https://example.com", action: "navigate" },
    null,
    2
  ),
};

export function ToolsPage() {
  const [activeTab, setActiveTab] = useState<TabId>("catalog");
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [hasToken, setHasToken] = useState(() => Boolean(getStoredAccessToken()));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [selectedTool, setSelectedTool] = useState<ToolDescriptor | null>(null);
  const [argsText, setArgsText] = useState("{}");
  const [approvedFlag, setApprovedFlag] = useState(false);
  const [execOutput, setExecOutput] = useState<string | null>(null);
  const [execError, setExecError] = useState<string | null>(null);

  const [connectTarget, setConnectTarget] = useState<string | null>(null);
  const [connectToken, setConnectToken] = useState("");
  const [connectLabel, setConnectLabel] = useState("");

  const [mcpName, setMcpName] = useState("");
  const [mcpUrl, setMcpUrl] = useState("");
  const [mcpDesc, setMcpDesc] = useState("");
  const [mcpError, setMcpError] = useState<string | null>(null);

  const toolsQuery = useToolsList(categoryFilter || undefined);
  const categoriesQuery = useToolCategories();
  const integrationsQuery = useIntegrationsList();
  const mcpQuery = useMCPServersList();
  const executionsQuery = useToolExecutions(hasToken);
  const approvalsQuery = useToolApprovals(hasToken);
  const mutations = useToolMutations();

  const tools = toolsQuery.data ?? [];
  const categories = categoriesQuery.data ?? [];
  const integrations = integrationsQuery.data ?? [];
  const mcpServers = mcpQuery.data ?? [];
  const executions = executionsQuery.data ?? [];
  const approvals = approvalsQuery.data ?? [];

  const pendingApprovals = approvals.filter((a) => a.status === "pending");
  const connectedIntegrations = integrations.filter((i) => i.connected).length;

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

  const handleSelectTool = (tool: ToolDescriptor) => {
    setSelectedTool(tool);
    setExecOutput(null);
    setExecError(null);
    setApprovedFlag(false);
    setArgsText(
      DEFAULT_ARGS_BY_TOOL[tool.name] ??
        JSON.stringify(
          Object.fromEntries(
            Object.keys(
              (tool.input_schema as { properties?: Record<string, unknown> })?.properties ?? {}
            ).map((k) => [k, ""])
          ),
          null,
          2
        )
    );
  };

  const handleRunTool = async () => {
    if (!selectedTool) return;
    setExecError(null);
    setExecOutput(null);
    try {
      const parsed = JSON.parse(argsText) as Record<string, unknown>;
      const res = await mutations.execute.mutateAsync({
        tool_name: selectedTool.name,
        arguments: parsed,
        approved: approvedFlag,
      });
      setExecOutput(JSON.stringify(res, null, 2));
    } catch (err) {
      setExecError(err instanceof Error ? err.message : "Execution failed.");
    }
  };

  const handleConnectSubmit = async () => {
    if (!connectTarget || !connectToken.trim()) return;
    await mutations.connectIntegration.mutateAsync({
      integrationName: connectTarget,
      auth_type: connectTarget === "github" || connectTarget === "productivity" ? "oauth2" : "api_key",
      token: connectToken.trim(),
      account_label: connectLabel.trim() || undefined,
    });
    setConnectTarget(null);
    setConnectToken("");
    setConnectLabel("");
  };

  const handleRegisterMCP = async () => {
    if (!mcpName.trim() || !mcpUrl.trim()) return;
    setMcpError(null);
    try {
      await mutations.registerMCP.mutateAsync({
        server_name: mcpName.trim(),
        transport: "http",
        endpoint_url: mcpUrl.trim(),
        description: mcpDesc.trim(),
        requires_approval: true,
      });
      setMcpName("");
      setMcpUrl("");
      setMcpDesc("");
    } catch (err) {
      setMcpError(err instanceof Error ? err.message : "Failed to register MCP server.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight flex items-center gap-2">
            <Wrench className="w-6 h-6 text-cyan-400" />
            Tools &amp; External Integrations
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Centralized tool registry, sandboxed execution, OAuth2/API connections, MCP servers, and approval gates.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {hasToken ? (
            <>
              <StatusBadge tone="success" label="Authenticated Session" />
              <button
                onClick={() => {
                  setStoredAccessToken(null);
                  setHasToken(false);
                }}
                className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300"
              >
                Sign Out
              </button>
            </>
          ) : (
            <StatusBadge tone="warning" label="Read-Only Catalog (Sign in to Execute)" />
          )}
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card-surface p-4">
          <div className="text-xs text-slate-400">Registered Tools</div>
          <div className="text-2xl font-bold text-white mt-1">{tools.length}</div>
          <div className="text-xs text-slate-500 mt-1">
            {tools.filter((t) => t.is_enabled).length} enabled across {categories.length} categories
          </div>
        </div>
        <div className="card-surface p-4">
          <div className="text-xs text-slate-400">Integrations Ready</div>
          <div className="text-2xl font-bold text-emerald-300 mt-1">
            {connectedIntegrations} / {integrations.length}
          </div>
          <div className="text-xs text-slate-500 mt-1">Secrets redacted &amp; user-scoped</div>
        </div>
        <div className="card-surface p-4">
          <div className="text-xs text-slate-400">MCP Servers</div>
          <div className="text-2xl font-bold text-cyan-300 mt-1">{mcpServers.length}</div>
          <div className="text-xs text-slate-500 mt-1">Trusted external tool gateways</div>
        </div>
        <div className="card-surface p-4">
          <div className="text-xs text-slate-400">Pending Approvals</div>
          <div className="text-2xl font-bold text-amber-300 mt-1">{pendingApprovals.length}</div>
          <div className="text-xs text-slate-500 mt-1">Consequential action checkpoints</div>
        </div>
      </div>

      {!hasToken && (
        <SectionCard
          title="Sign In to Unlock Tool Execution, Connections & Approvals"
          subtitle="Authenticated JWT is required to run tools, connect integrations, or resolve approvals."
        >
          <div className="flex flex-wrap items-center gap-3">
            <KeyRound className="w-4 h-4 text-slate-400" />
            <input
              type="email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
            />
            <input
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
            />
            <button
              onClick={handleLogin}
              className="px-4 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-sm font-medium text-white"
            >
              Sign In
            </button>
            {authError && <span className="text-xs text-rose-400">{authError}</span>}
          </div>
        </SectionCard>
      )}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
        {(
          [
            ["catalog", "Tool Catalog", Wrench],
            ["integrations", "Integrations", Plug],
            ["mcp", "MCP Servers", Server],
            ["history", "Execution History", Activity],
            ["approvals", `Approvals (${pendingApprovals.length})`, ShieldAlert],
          ] as const
        ).map(([id, label, Icon]) => (
          <button
            key={id}
            onClick={() => setActiveTab(id)}
            className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-sm font-medium transition-colors ${
              activeTab === id
                ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                : "text-slate-400 hover:text-white hover:bg-slate-800/70"
            }`}
          >
            <Icon className="w-4 h-4" />
            {label}
          </button>
        ))}
      </div>

      {activeTab === "catalog" && (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
          <div className="xl:col-span-2 space-y-4">
            <div className="flex flex-wrap gap-2">
              <button
                onClick={() => setCategoryFilter("")}
                className={`px-3 py-1 rounded-full text-xs font-medium border ${
                  categoryFilter === ""
                    ? "bg-cyan-500/20 text-cyan-300 border-cyan-500/40"
                    : "border-slate-700 text-slate-400 hover:text-white"
                }`}
              >
                All Categories
              </button>
              {categories.map((cat) => (
                <button
                  key={cat.category}
                  onClick={() => setCategoryFilter(cat.category)}
                  className={`px-3 py-1 rounded-full text-xs font-medium border ${
                    categoryFilter === cat.category
                      ? "bg-cyan-500/20 text-cyan-300 border-cyan-500/40"
                      : "border-slate-700 text-slate-400 hover:text-white"
                  }`}
                >
                  {cat.category} ({cat.enabled}/{cat.total})
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {tools.map((tool) => (
                <div
                  key={tool.name}
                  className={`card-surface p-4 flex flex-col justify-between gap-3 border ${
                    selectedTool?.name === tool.name ? "border-cyan-500/60" : "border-slate-800"
                  }`}
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-semibold text-white">{tool.name}</h3>
                        <span className="text-[11px] uppercase tracking-wider text-cyan-400">
                          {tool.category}
                        </span>
                      </div>
                      <StatusBadge
                        tone={tool.is_enabled ? "success" : "neutral"}
                        label={tool.is_enabled ? "Enabled" : "Disabled"}
                      />
                    </div>
                    <p className="text-xs text-slate-400 mt-2">{tool.description}</p>
                    <div className="flex flex-wrap gap-1.5 mt-3">
                      {tool.requires_approval && (
                        <StatusBadge tone="warning" label="Approval Gate" />
                      )}
                      {tool.is_external && <StatusBadge tone="info" label="External" />}
                    </div>
                  </div>
                  <div className="flex items-center justify-between pt-2 border-t border-slate-800/80">
                    <button
                      onClick={() => handleSelectTool(tool)}
                      className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200"
                    >
                      <Play className="w-3.5 h-3.5" />
                      Inspect &amp; Run
                    </button>
                    {hasToken && (
                      <button
                        onClick={() =>
                          mutations.toggle.mutate({
                            toolName: tool.name,
                            isEnabled: !tool.is_enabled,
                          })
                        }
                        className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-white"
                      >
                        <Power className="w-3.5 h-3.5" />
                        {tool.is_enabled ? "Disable" : "Enable"}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <SectionCard
            title={selectedTool ? `Test Runner: ${selectedTool.name}` : "Select a Tool"}
            subtitle="Validate JSON arguments, test approval gates, and inspect redacted outputs."
          >
            {selectedTool ? (
              <div className="space-y-4">
                <div className="text-xs text-slate-400">
                  Permissions:{" "}
                  <span className="text-slate-200">
                    {selectedTool.required_permissions.length > 0
                      ? selectedTool.required_permissions.join(", ")
                      : "None (Workspace Safe)"}
                  </span>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">
                    Arguments (JSON)
                  </label>
                  <textarea
                    rows={7}
                    value={argsText}
                    onChange={(e) => setArgsText(e.target.value)}
                    className="w-full rounded-lg bg-slate-950 border border-slate-700 p-2.5 text-xs font-mono text-slate-200"
                  />
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={approvedFlag}
                    onChange={(e) => setApprovedFlag(e.target.checked)}
                    className="rounded border-slate-700"
                  />
                  Grant explicit execution approval for privileged tools
                </label>
                <button
                  disabled={!hasToken || mutations.execute.isPending}
                  onClick={handleRunTool}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-sm font-medium text-white"
                >
                  <Play className="w-4 h-4" />
                  {mutations.execute.isPending ? "Executing..." : "Execute Tool"}
                </button>
                {execError && (
                  <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
                    {execError}
                  </div>
                )}
                {execOutput && (
                  <pre className="p-3 rounded-lg bg-slate-950 border border-slate-800 text-[11px] font-mono text-emerald-300 overflow-x-auto max-h-72">
                    {execOutput}
                  </pre>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-400">
                Choose any tool card on the left to inspect its JSON schema and run a live test call.
              </p>
            )}
          </SectionCard>
        </div>
      )}

      {activeTab === "integrations" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {integrations.map((item) => (
              <div key={item.integration_name} className="card-surface p-4 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-white">{item.display_name}</h3>
                    <div className="text-xs text-slate-400">
                      {item.integration_name} &bull; {item.auth_type}
                    </div>
                  </div>
                  <StatusBadge
                    tone={item.connected ? "success" : "neutral"}
                    label={item.status}
                  />
                </div>
                {item.token_hint && (
                  <div className="text-xs text-slate-400">
                    Credential: <code className="text-cyan-300">{item.token_hint}</code>
                  </div>
                )}
                {hasToken && item.auth_type !== "local_sandbox" && item.auth_type !== "none" && (
                  <div className="flex gap-2 pt-2">
                    <button
                      onClick={() => setConnectTarget(item.integration_name)}
                      className="px-3 py-1.5 rounded-lg bg-cyan-600/20 border border-cyan-500/40 text-xs text-cyan-300 hover:bg-cyan-600/30"
                    >
                      <Link2 className="w-3.5 h-3.5 inline mr-1" />
                      {item.connected ? "Update Token" : "Connect"}
                    </button>
                    {item.connected && item.status === "connected" && (
                      <button
                        onClick={() => mutations.disconnectIntegration.mutate(item.integration_name)}
                        className="px-3 py-1.5 rounded-lg bg-slate-800 text-xs text-slate-300 hover:bg-slate-700"
                      >
                        Disconnect
                      </button>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>

          {connectTarget && (
            <SectionCard
              title={`Connect Integration: ${connectTarget}`}
              subtitle="Credentials are stored server-side per user and never displayed back in raw form."
            >
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <input
                  type="password"
                  placeholder="API Key or OAuth2 Access Token"
                  value={connectToken}
                  onChange={(e) => setConnectToken(e.target.value)}
                  className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
                />
                <input
                  type="text"
                  placeholder="Account label (optional)"
                  value={connectLabel}
                  onChange={(e) => setConnectLabel(e.target.value)}
                  className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
                />
                <div className="flex gap-2">
                  <button
                    onClick={handleConnectSubmit}
                    className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-sm font-medium text-white"
                  >
                    Save Connection
                  </button>
                  <button
                    onClick={() => setConnectTarget(null)}
                    className="px-3 py-2 rounded-lg bg-slate-800 text-sm text-slate-300"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            </SectionCard>
          )}
        </div>
      )}

      {activeTab === "mcp" && (
        <div className="space-y-6">
          <SectionCard
            title="Register Trusted MCP Server"
            subtitle="Connect external HTTP/SSE Model Context Protocol endpoints with strict URL validation."
          >
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <input
                type="text"
                placeholder="Server name (e.g. docs-mcp)"
                value={mcpName}
                onChange={(e) => setMcpName(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
              />
              <input
                type="url"
                placeholder="https://mcp.example.com/rpc"
                value={mcpUrl}
                onChange={(e) => setMcpUrl(e.target.value)}
                className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white md:col-span-2"
              />
              <button
                disabled={!hasToken}
                onClick={handleRegisterMCP}
                className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-sm font-medium text-white"
              >
                Add MCP Server
              </button>
            </div>
            <input
              type="text"
              placeholder="Description (optional)"
              value={mcpDesc}
              onChange={(e) => setMcpDesc(e.target.value)}
              className="mt-3 w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
            />
            {mcpError && <p className="text-xs text-rose-400 mt-2">{mcpError}</p>}
          </SectionCard>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {mcpServers.length === 0 ? (
              <div className="card-surface p-6 text-sm text-slate-400">
                No trusted MCP servers registered yet.
              </div>
            ) : (
              mcpServers.map((srv) => (
                <div key={srv.server_name} className="card-surface p-4 space-y-3">
                  <div className="flex items-start justify-between">
                    <div>
                      <h3 className="text-sm font-semibold text-white">{srv.server_name}</h3>
                      <div className="text-xs text-slate-400">{srv.endpoint_url}</div>
                    </div>
                    <StatusBadge
                      tone={srv.health_status === "healthy" ? "success" : "warning"}
                      label={srv.health_status}
                    />
                  </div>
                  <div className="text-xs text-slate-400">
                    Discovered Tools: {srv.discovered_tools.length}
                  </div>
                  {hasToken && (
                    <div className="flex flex-wrap gap-2">
                      <button
                        onClick={() => mutations.discoverMCP.mutate(srv.server_name)}
                        className="px-3 py-1.5 rounded-lg bg-cyan-600/20 border border-cyan-500/40 text-xs text-cyan-300"
                      >
                        <RefreshCw className="w-3 h-3 inline mr-1" />
                        Discover Tools
                      </button>
                      <button
                        onClick={() => mutations.checkMCPHealth.mutate(srv.server_name)}
                        className="px-3 py-1.5 rounded-lg bg-slate-800 text-xs text-slate-300"
                      >
                        Ping
                      </button>
                      <button
                        onClick={() => mutations.deleteMCP.mutate(srv.server_name)}
                        className="px-3 py-1.5 rounded-lg bg-rose-500/15 text-xs text-rose-300"
                      >
                        <Trash2 className="w-3 h-3 inline mr-1" />
                        Remove
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {activeTab === "history" && (
        <SectionCard
          title="Tool Execution Audit Log"
          subtitle="Recent tool invocations with timings and redacted payloads."
        >
          {executions.length === 0 ? (
            <p className="text-sm text-slate-400">No tool executions recorded yet.</p>
          ) : (
            <div className="space-y-2">
              {executions.map((item) => (
                <div
                  key={item.execution_id}
                  className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-lg bg-slate-900/70 border border-slate-800"
                >
                  <div>
                    <div className="text-sm font-medium text-white">
                      {item.tool}{" "}
                      <span className="text-xs text-slate-500">({item.category})</span>
                    </div>
                    <div className="text-xs text-slate-400">
                      {item.duration_ms} ms &bull; {item.timestamp}
                    </div>
                  </div>
                  <StatusBadge
                    tone={
                      item.status === "success"
                        ? "success"
                        : item.status === "approval_required"
                        ? "warning"
                        : "error"
                    }
                    label={item.status}
                  />
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      )}

      {activeTab === "approvals" && (
        <SectionCard
          title="Tool Approval Center"
          subtitle="Approve or reject pending consequential tool calls."
        >
          {approvals.length === 0 ? (
            <p className="text-sm text-slate-400">No approval requests queued.</p>
          ) : (
            <div className="space-y-3">
              {approvals.map((app) => (
                <div
                  key={app.approval_id}
                  className="p-4 rounded-lg bg-slate-900/70 border border-slate-800 space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-sm font-semibold text-white">{app.tool_name}</div>
                      <div className="text-xs text-slate-400">{app.reason}</div>
                    </div>
                    <StatusBadge
                      tone={
                        app.status === "approved"
                          ? "success"
                          : app.status === "pending"
                          ? "warning"
                          : "error"
                      }
                      label={app.status}
                    />
                  </div>
                  <pre className="p-2 rounded bg-slate-950 text-[11px] font-mono text-slate-300 overflow-x-auto">
                    {JSON.stringify(app.arguments_preview, null, 2)}
                  </pre>
                  {app.status === "pending" && hasToken && (
                    <div className="flex gap-2">
                      <button
                        onClick={() =>
                          mutations.decideApproval.mutate({
                            approvalId: app.approval_id,
                            decision: "approved",
                          })
                        }
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-medium text-white"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Approve
                      </button>
                      <button
                        onClick={() =>
                          mutations.decideApproval.mutate({
                            approvalId: app.approval_id,
                            decision: "rejected",
                          })
                        }
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-medium text-white"
                      >
                        <X className="w-3.5 h-3.5" />
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      )}
    </div>
  );
}
