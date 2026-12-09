export interface AgentPerformanceItem {
  agent_slug: string;
  total_executions: number;
  success_count: number;
  failure_count: number;
  external_failure_count: number;
  success_rate: number;
  failure_rate: number;
  avg_duration_ms: number;
  verification_pass_rate: number;
  retry_count: number;
  total_tokens: number;
  avg_feedback: number | null;
  tool_dependencies: Record<string, number>;
  last_executed_at: string | null;
}

export interface PerformanceSummary {
  total_agent_executions: number;
  overall_agent_success_rate: number;
  external_failures_isolated: number;
  workflow_metrics: {
    total_workflows: number;
    completed_workflows: number;
    failed_workflows: number;
    replanned_workflows: number;
    workflow_success_rate: number;
  };
  agents: AgentPerformanceItem[];
  recovery_statistics: {
    total_incidents: number;
    recovered_count: number;
    escalated_count: number;
    recovery_rate: number;
    failure_patterns: Record<string, number>;
  };
  recent_incidents: Array<Record<string, unknown>>;
}

export interface ProposedPatchItem {
  file_path: string;
  change_type: string;
  unified_diff: string;
  original_checksum: string | null;
  regression_test_code: string;
}

export interface ValidationReport {
  passed: boolean;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  tests_run: number;
  duration_ms: number;
  sandbox_isolated: boolean;
  validated_at: string;
}

export interface ApprovalRecord {
  decision: "approved" | "rejected";
  decided_by_user_id: string | null;
  comment: string | null;
  decided_at: string;
}

export interface ImprovementProposalItem {
  change_id: string;
  title: string;
  category: string;
  problem_description: string;
  evidence: Record<string, unknown>;
  proposed_modification: string;
  expected_benefit: string;
  affected_components: string[];
  risk_level: "low" | "medium" | "high";
  rollback_plan: string;
  test_status: "not_run" | "passed" | "failed";
  approval_status: "pending" | "approved" | "rejected";
  deployment_status: "not_deployed" | "deployed" | "rolled_back";
  patches: ProposedPatchItem[];
  validation: ValidationReport | null;
  approval: ApprovalRecord | null;
  created_at: string;
  updated_at: string;
}

export interface AutonomySettings {
  autonomy_level: number;
  max_allowed_level: number;
  max_iterations: number;
  max_retries: number;
  execution_budget_tokens: number;
  require_approval_for_external: boolean;
  description: string;
}
