export type ProviderDetailedHealth =
  | "connected"
  | "configured"
  | "unconfigured"
  | "unavailable"
  | "authentication_failed"
  | "rate_limited"
  | "error";

export interface ModelProviderHealth {
  slug: string;
  name: string;
  configured: boolean;
  model_configured: boolean;
  active_model: string | null;
  health: ProviderDetailedHealth;
  available: boolean;
  detail: string;
  latency_ms: number | null;
  last_success_at: string | null;
  checked_at: string;
  auth_failures: number;
  rate_limit_hits: number;
  is_default: boolean;
  is_fallback: boolean;
  is_approved: boolean;
}

export interface AvailableModel {
  id: string;
  display_name: string;
  provider: string;
  version?: string | null;
  context_window: number | null;
  max_output_tokens: number | null;
  supports_streaming: boolean;
  input_modalities?: string[];
  output_modalities?: string[];
  supports_text?: boolean;
  supports_vision?: boolean;
  supports_ocr?: boolean;
  supports_image_generation?: boolean;
  supports_audio?: boolean;
  supports_video?: boolean;
  supports_tool_calling?: boolean;
  supports_structured_output?: boolean;
  categories?: string[];
  available?: boolean;
  deprecated?: boolean;
  source: string;
  metadata: Record<string, unknown>;
}

export interface AgentModelBinding {
  provider: string;
  model?: string | null;
  temperature?: number | null;
  max_tokens?: number | null;
}

export interface PricingRule {
  input_per_1m_usd: number;
  output_per_1m_usd: number;
}

export interface ModelRoutingConfig {
  default_provider: string;
  default_models: Record<string, string>;
  fallback_enabled: boolean;
  fallback_provider: string | null;
  approved_providers: string[];
  default_temperature: number;
  default_max_tokens: number;
  agent_assignments: Record<string, AgentModelBinding>;
  pricing: Record<string, PricingRule>;
}

export interface UpdateModelConfigPayload {
  default_provider?: string;
  default_models?: Record<string, string>;
  fallback_enabled?: boolean;
  fallback_provider?: string | null;
  approved_providers?: string[];
  default_temperature?: number;
  default_max_tokens?: number;
  agent_assignments?: Record<string, AgentModelBinding>;
}

export interface UpdateModelConfigResponse {
  persisted: boolean;
  config: ModelRoutingConfig;
}

export interface UsageTotals {
  requests: number;
  successful_requests: number;
  failed_requests: number;
  fallback_events: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number | null;
}

export interface UsageProviderBreakdown {
  provider: string;
  requests: number;
  successes: number;
  failures: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface UsageRecord {
  id: string;
  provider_slug: string;
  model_identifier: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  duration_ms: number | null;
  success: boolean;
  fallback_used: boolean;
  fallback_from_provider: string | null;
  error_message: string | NoneOrString;
  estimated_cost_usd: number | null;
  request_type: string;
  agent_slug: string | null;
  created_at: string | null;
}

type NoneOrString = string | null;

export interface UsageSummaryResponse {
  source: string;
  totals: UsageTotals;
  by_provider: UsageProviderBreakdown[];
  recent_requests: UsageRecord[];
  fallback_history: UsageRecord[];
}

export interface StreamEventFrame {
  event: "status" | "fallback" | "delta" | "usage" | "done" | "error";
  provider: string;
  model: string;
  delta?: string;
  content?: string;
  usage?: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
  latency_ms?: number;
  fallback_used?: boolean;
  original_provider?: string;
  fallback_reason?: string;
  error?: string;
  metadata?: Record<string, unknown>;
}

export interface StreamRequestPayload {
  messages: Array<{ role: "system" | "user" | "assistant"; content: string }>;
  provider?: string;
  model?: string;
  system_instruction?: string;
  temperature?: number;
  max_tokens?: number;
  allow_fallback?: boolean;
}
