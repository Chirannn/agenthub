import { apiClient } from "@/services/apiClient";
import { getStoredAccessToken } from "@/services/modelService";

function authHeaders() {
  const token = getStoredAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

export interface SystemIntelligenceOverview {
  observed_at: string;
  overall_status: string;
  component_health: Record<string, string>;
  active_workflows: Array<Record<string, unknown>>;
  queue_status: Record<string, number>;
  agent_status: Array<Record<string, unknown>>;
  provider_availability: Array<Record<string, unknown>>;
  tool_status: Record<string, unknown>;
  recent_failures: Array<Record<string, unknown>>;
  performance_metrics: Record<string, unknown>;
  pending_improvement_proposals: Array<Record<string, unknown>>;
  bottlenecks_and_inefficiencies: string[];
  recommendations: string[];
}

export interface HealingEvent {
  healing_id: string;
  target: string;
  incident_id: string | null;
  autonomy_level: number;
  action_taken: string;
  outcome: string;
  reversible: boolean;
  created_at: string;
}

export interface DiagnosticReport {
  incident_id: string;
  affected_component: string;
  detected_problem: string;
  probable_root_cause: string;
  confidence: number;
  recommended_action: string;
  risk_level: string;
  requires_human_intervention: boolean;
  recovery_status: string;
}

export interface LearningInsights {
  total_signals: number;
  top_performing_agents: Array<Record<string, unknown>>;
  underperforming_agents: Array<Record<string, unknown>>;
  unreliable_tools: Array<Record<string, unknown>>;
  workflow_completion_rate: number;
  provider_reliability: Record<string, unknown>;
  recent_signals: Array<Record<string, unknown>>;
  policy_note: string;
}

export interface OptimizationExperiment {
  experiment_id: string;
  version_tag: string;
  target_area: string;
  target_component: string;
  expected_benefit: string;
  potential_risks: string;
  evaluation_method: string;
  approval_status: string;
  created_at: string;
}

export interface ResourceIntelligence {
  limits: {
    max_concurrent_workflows: number;
    max_tokens_per_task: number;
    monthly_budget_usd: number;
  };
  concurrent_workflows: number;
  concurrency_utilization_pct: number;
  provider_usage: Record<string, unknown>;
  api_metrics: Record<string, unknown>;
  recommendations: Array<{
    recommendation_id: string;
    category: string;
    target_component: string;
    title: string;
    estimated_token_savings: number;
    estimated_cost_savings_usd: number;
    recommended_action: string;
  }>;
  safety_note: string;
}

export const intelligenceService = {
  async getOverview(): Promise<SystemIntelligenceOverview> {
    const { data } = await apiClient.get<SystemIntelligenceOverview>("/intelligence/overview", {
      headers: authHeaders(),
    });
    return data;
  },

  async getDiagnostics(): Promise<DiagnosticReport[]> {
    const { data } = await apiClient.get<DiagnosticReport[]>("/intelligence/diagnostics", {
      headers: authHeaders(),
    });
    return data;
  },

  async listHealingEvents(): Promise<HealingEvent[]> {
    const { data } = await apiClient.get<HealingEvent[]>("/intelligence/healing/events", {
      headers: authHeaders(),
    });
    return data;
  },

  async triggerHeal(payload: {
    target: "provider" | "agent" | "workflow" | "database" | "redis" | "tool";
    task_id?: string;
    failed_provider?: string;
    agent_slug?: string;
    tool_name?: string;
  }): Promise<HealingEvent> {
    const { data } = await apiClient.post<HealingEvent>("/intelligence/heal", payload, {
      headers: authHeaders(),
    });
    return data;
  },

  async getLearningInsights(): Promise<LearningInsights> {
    const { data } = await apiClient.get<LearningInsights>("/intelligence/learning/insights", {
      headers: authHeaders(),
    });
    return data;
  },

  async listOptimizations(): Promise<OptimizationExperiment[]> {
    const { data } = await apiClient.get<OptimizationExperiment[]>("/intelligence/optimizations", {
      headers: authHeaders(),
    });
    return data;
  },

  async decideOptimization(experimentId: string, approve: boolean): Promise<OptimizationExperiment> {
    const { data } = await apiClient.post<OptimizationExperiment>(
      `/intelligence/optimizations/${encodeURIComponent(experimentId)}/decide`,
      { approve },
      { headers: authHeaders() }
    );
    return data;
  },

  async rollbackOptimization(experimentId: string): Promise<OptimizationExperiment> {
    const { data } = await apiClient.post<OptimizationExperiment>(
      `/intelligence/optimizations/${encodeURIComponent(experimentId)}/rollback`,
      {},
      { headers: authHeaders() }
    );
    return data;
  },

  async getResourceIntelligence(): Promise<ResourceIntelligence> {
    const { data } = await apiClient.get<ResourceIntelligence>("/intelligence/resources", {
      headers: authHeaders(),
    });
    return data;
  },
};
