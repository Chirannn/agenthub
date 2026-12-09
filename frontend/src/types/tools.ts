export type ToolCategory =
  | "web_search"
  | "browser"
  | "filesystem"
  | "documents"
  | "code"
  | "productivity"
  | "developer"
  | "custom"
  | "mcp"
  | "data";

export interface ToolDescriptor {
  name: string;
  category: ToolCategory;
  description: string;
  capabilities: string[];
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  required_permissions: string[];
  requires_approval: boolean;
  is_enabled: boolean;
  is_external: boolean;
  is_idempotent: boolean;
  integration_name?: string | null;
  version: string;
  health_status: "healthy" | "degraded" | "unavailable";
  timeout_seconds: number;
  rate_limit_per_minute: number;
  consequential_actions: string[];
}

export interface ToolCategorySummary {
  category: string;
  total: number;
  enabled: number;
  approval_required: number;
}

export interface ToolExecutionResult {
  execution_id: string;
  tool_name: string;
  category: string;
  status: "success" | "failed" | "approval_required" | "blocked";
  output: Record<string, unknown>;
  normalized_summary: string;
  duration_ms: number;
  idempotency_key?: string | null;
  replayed_idempotent: boolean;
  approval_id?: string | null;
  error_message?: string | null;
  untrusted_external_data: boolean;
  timestamp: string;
  metadata: Record<string, unknown>;
}

export interface ToolExecutionHistoryItem {
  execution_id: string;
  tool: string;
  category: string;
  status: string;
  approval_status: string;
  duration_ms: number;
  user_id?: string | null;
  task_id?: string | null;
  arguments_preview: Record<string, unknown>;
  error?: string | null;
  timestamp: string;
}

export interface ToolApprovalItem {
  approval_id: string;
  tool_name: string;
  category: string;
  user_id?: string | null;
  task_id?: string | null;
  reason: string;
  arguments_preview: Record<string, unknown>;
  status: "pending" | "approved" | "rejected";
  decided_by?: string | null;
  comment?: string | null;
  created_at: string;
  decided_at?: string | null;
}

export interface IntegrationConnectionInfo {
  integration_name: string;
  display_name: string;
  category: string;
  auth_type: "oauth2" | "api_key" | "local_sandbox" | "none";
  connected: boolean;
  status: "connected" | "disconnected" | "configured_env" | "expired" | "error";
  account_label?: string | null;
  scopes: string[];
  token_hint?: string | null;
  expires_at?: string | null;
  updated_at?: string | null;
  requires_env_or_user_auth: boolean;
}

export interface MCPServerDescriptor {
  server_name: string;
  transport: string;
  endpoint_url: string;
  description: string;
  trusted: boolean;
  requires_approval: boolean;
  is_enabled: boolean;
  health_status: "healthy" | "degraded" | "unreachable" | "unknown";
  discovered_tools: string[];
  last_checked_at?: string | null;
  last_error?: string | null;
}
