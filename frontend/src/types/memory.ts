export type MemoryCategory =
  | "short_term"
  | "long_term"
  | "episodic"
  | "semantic"
  | "working";

export type RetentionPolicy = "ephemeral" | "standard" | "long_lived" | "pinned";
export type RetentionStatus = "active" | "outdated" | "superseded" | "expired";

export interface MemoryItem {
  id: string;
  user_id: string | null;
  conversation_id: string | null;
  task_id: string | null;
  memory_type: MemoryCategory;
  scope: string;
  project_key: string | null;
  source: string;
  content: string;
  summary: string;
  importance_score: number;
  confidence_score: number;
  retention_policy: RetentionPolicy;
  retention_status: RetentionStatus;
  superseded_by_id: string | null;
  feedback_score: number;
  has_embedding: boolean;
  relevance_score: number | null;
  last_accessed_at: string | null;
  expires_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  metadata: Record<string, unknown>;
}

export interface MemoryStats {
  total_memories: number;
  by_category: Record<string, number>;
  by_status: Record<string, number>;
  with_embeddings: number;
  embedding_provider_configured: boolean;
  memory_enabled: boolean;
  default_retention_policy: RetentionPolicy;
  recent_memories: MemoryItem[];
}

export interface MemoryPreferences {
  memory_enabled: boolean;
  default_retention_policy: RetentionPolicy;
  auto_ingest_tasks: boolean;
}

export interface MemorySearchResponse {
  mode_used: string;
  embedding_available: boolean;
  results: MemoryItem[];
}

export interface ConversationItem {
  conversation_id: string;
  title: string;
  project_key: string | null;
  summary: string;
  decisions: string[];
  constraints: string[];
  unresolved_questions: string[];
  message_count: number;
  summary_updated_at: string | null;
}

export interface ConversationSummary {
  conversation_id: string;
  title: string;
  project_key: string | null;
  summary: string;
  decisions: string[];
  constraints: string[];
  unresolved_questions: string[];
  message_count: number;
  summarized_message_count: number;
  summary_updated_at: string | null;
}
