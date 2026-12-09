export interface SubtaskItem {
  step_id: string;
  title: string;
  assigned_agent: string;
  instructions: string;
  depends_on: string[];
  parallel_group: number;
  completion_criteria: string;
  status: "pending" | "running" | "completed" | "failed" | "blocked" | "cancelled";
  retries: number;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  summary: string;
  output: Record<string, unknown>;
  error: string | null;
}

export interface ApprovalRequest {
  request_id: string;
  kind: "approval" | "clarification";
  reason: string;
  proposed_actions: string[];
  requested_at: string;
  resolved: boolean;
  decision: string | null;
  comment: string | null;
}

export interface WorkflowEventItem {
  event_id: string;
  task_id: string;
  event_type: string;
  stage: string;
  agent_slug: string | null;
  message: string;
  payload: Record<string, unknown>;
  timestamp: string;
}

export interface TaskEvaluationItem {
  evaluation_id: string;
  task_id: string;
  evaluation_status: "PASS" | "PASS_WITH_WARNINGS" | "NEEDS_REVISION" | "FAIL";
  quality_score: number;
  confidence_score: number;
  criteria_scores: Record<string, number>;
  passed_criteria: string[];
  failed_criteria: string[];
  missing_requirements: string[];
  recommended_actions: string[];
  evidence_summary: string[];
  confidence_note?: string;
}

export interface TaskSummary {
  task_id: string;
  title: string;
  original_user_request: string;
  task_objective: string;
  task_complexity: string;
  task_category: string;
  execution_status:
    | "pending"
    | "running"
    | "paused"
    | "waiting_approval"
    | "waiting_clarification"
    | "completed"
    | "failed"
    | "cancelled";
  current_stage: string;
  assigned_agents: string[];
  retry_count: number;
  iteration_count: number;
  approval_request: ApprovalRequest | null;
  verification_result: Record<string, unknown> | null;
  final_response: string;
  error_details: Array<Record<string, unknown>>;
  timestamps: Record<string, string>;
  autonomy_level?: number;
  reasoning_stage?: string;
  evaluation_result?: TaskEvaluationItem | null;
  replan_count?: number;
  resource_usage?: {
    prompt_tokens?: number;
    completion_tokens?: number;
    total_tokens?: number;
    duration_ms?: number;
  };
}

export interface WorkflowDetail extends TaskSummary {
  user_id: string | null;
  conversation_id: string | null;
  correlation_id: string;
  execution_plan: Record<string, unknown>;
  subtasks: SubtaskItem[];
  dependencies: Record<string, string[]>;
  memory_context: Array<Record<string, unknown>>;
  agent_messages: Array<Record<string, unknown>>;
  agent_results: Record<string, Record<string, unknown>>;
  clarification_needed: string | null;
  max_retries: number;
  max_iterations: number;
  events: WorkflowEventItem[];
  reasoning_analysis?: Record<string, unknown>;
  execution_strategy?: Record<string, unknown>;
  reflection_result?: Record<string, unknown> | null;
  failure_incidents?: Array<Record<string, unknown>>;
  recovery_attempts?: Array<Record<string, unknown>>;
  max_replans?: number;
}

export interface TaskCreatePayload {
  title: string;
  prompt: string;
  conversation_id?: string;
  max_concurrency?: number;
  autonomy_level?: number;
  permissions?: {
    allow_web_search?: boolean;
    allow_sandbox_exec?: boolean;
    allow_memory_read?: boolean;
    allow_memory_write?: boolean;
    allow_external_tools?: boolean;
    require_approval_for_consequential?: boolean;
    project_key?: string;
  };
}

export interface ApprovalDecisionPayload {
  decision: "approved" | "rejected" | "clarified";
  comment?: string;
}
