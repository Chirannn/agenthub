export interface AgentSummary {
  slug: string;
  name: string;
  role: string;
  description: string;
  capabilities: string[];
  permission_boundaries: string[];
  enabled: boolean;
  status: string;
  assigned_provider: string | null;
  assigned_model: string | null;
  temperature: number;
  max_tokens: number;
  last_execution_at: string | null;
  last_error: string | null;
  system_prompt_preview: string;
}

export interface AgentCapabilities {
  slug: string;
  name: string;
  role: string;
  capabilities: string[];
  permission_boundaries: string[];
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown> | null;
}

export interface AgentConfigUpdatePayload {
  enabled?: boolean;
  provider?: string;
  model?: string | null;
  temperature?: number;
  max_tokens?: number;
}

export interface AgentExecutionRequest {
  payload: Record<string, unknown>;
  task_id?: string;
  conversation_id?: string;
  timeout_seconds?: number;
  permissions?: {
    allow_web_search?: boolean;
    allow_sandbox_exec?: boolean;
    allow_memory_read?: boolean;
    allow_memory_write?: boolean;
    allow_external_tools?: boolean;
    approved_tools?: string[];
  };
}

export interface AgentExecutionResult {
  execution_id: string;
  agent_slug: string;
  status: string;
  output: Record<string, unknown>;
  raw_text: string;
  provider: string | null;
  model: string | null;
  usage: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
  duration_ms: number;
  error: string | null;
  warnings: string[];
  started_at: string;
  completed_at: string;
}

export interface AgentCommunicationLogItem {
  message_id: string;
  sender_agent: string;
  receiver_agent: string;
  task_id: string | null;
  message_type: string;
  payload: Record<string, unknown>;
  timestamp: string;
}
