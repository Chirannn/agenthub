export type ThemeMode = "light" | "dark" | "system";
export type InterfaceDensity = "comfortable" | "compact";

export interface PlatformUser {
  id: string;
  email: string;
  username: string;
  full_name: string | null;
  role: string;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
}

export interface InferredPreferenceItem {
  key: string;
  value: unknown;
  confidence: number;
  source: string;
  confirmed: boolean;
}

export interface UserPreferences {
  user_id: string;
  theme: ThemeMode;
  language: string;
  timezone: string;
  interface_density: InterfaceDensity;
  default_workspace: string;
  preferred_response_format: "concise" | "structured" | "detailed";
  preferred_provider: string | null;
  default_model: string | null;
  notification_preferences: {
    task_completed: boolean;
    task_failed: boolean;
    approval_required: boolean;
    agent_failure: boolean;
    tool_issue: boolean;
    memory_event: boolean;
    improvement_proposal: boolean;
    system_announcement: boolean;
  };
  accessibility_preferences: {
    reduced_motion: boolean;
    high_contrast: boolean;
    keyboard_shortcuts: boolean;
  };
  inferred_preferences: InferredPreferenceItem[];
  updated_at: string;
}

export interface ProjectItem {
  project_id: string;
  owner_id: string;
  organization_id: string | null;
  name: string;
  description: string;
  status: "active" | "archived";
  summary: string;
  files: string[];
  created_at: string;
  updated_at: string;
}

export interface ProjectWorkspaceBundle {
  project: ProjectItem;
  tasks: Array<{
    task_id: string;
    title: string;
    execution_status: string;
    final_response: string;
    timestamps: Record<string, string>;
  }>;
  conversations: Array<{
    conversation_id: string;
    title: string;
    status?: string;
    summary?: string;
    message_count?: number;
  }>;
  memories: Array<Record<string, unknown>>;
  files: string[];
  members: Array<{
    member_id: string;
    user_id: string;
    role: string;
    joined_at: string;
  }>;
  comments: Array<{
    comment_id: string;
    user_id: string;
    author_name: string;
    content: string;
    task_ref: string | null;
    created_at: string;
  }>;
}

export interface NotificationItem {
  notification_id: string;
  user_id: string;
  category: string;
  severity: "info" | "success" | "warning" | "error";
  title: string;
  message: string;
  resource_type: string | null;
  resource_id: string | null;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface SearchHit {
  category: string;
  resource_id: string;
  title: string;
  excerpt: string;
  route: string;
  metadata: Record<string, unknown>;
}

export interface SearchResponse {
  query: string;
  total: number;
  limit: number;
  offset: number;
  results: SearchHit[];
}

export interface AnalyticsOverview {
  tasks: {
    total_tasks: number;
    completed_tasks: number;
    failed_tasks: number;
    cancelled_tasks: number;
    avg_completion_duration_ms: number;
    parallel_execution_frequency: number;
    verification_pass_rate: number;
  };
  agents: {
    agents: Array<{
      agent_slug: string;
      total_executions: number;
      success_rate: number;
      failure_rate: number;
      avg_duration_ms: number;
      total_tokens: number;
    }>;
    workflow_metrics: Record<string, number>;
    recovery_statistics: Record<string, unknown>;
  };
  tools: {
    total_executions: number;
    successful_executions: number;
    failed_executions: number;
    top_tools: Array<{ tool_name: string; count: number }>;
  };
  usage: {
    total_requests: number;
    total_tokens: number;
    estimated_cost_usd?: number | null;
    by_provider?: Record<string, Record<string, unknown>>;
  };
}

export interface OrganizationItem {
  organization_id: string;
  name: string;
  slug: string;
  description: string;
  plan_tier: string;
  is_active: boolean;
  settings: Record<string, unknown>;
  usage_limits: Record<string, unknown>;
  created_at: string;
}

export interface ConversationItem {
  conversation_id: string;
  title: string;
  status?: string;
  project_key?: string | null;
  summary?: string;
  message_count?: number;
  created_at?: string;
  messages?: Array<{
    id: string;
    role: string;
    content: string;
    created_at: string;
  }>;
}
