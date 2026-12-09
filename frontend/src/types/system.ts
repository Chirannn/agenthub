export interface DependencyStatus {
  status: string;
  available: boolean;
  latency_ms: number | null;
  detail: string;
}

export interface DatabaseStatus extends DependencyStatus {
  service?: string;
  type?: string;
  journal_mode?: string | null;
  foreign_keys_enabled?: boolean;
  database_path?: string | null;
  size_bytes?: number;
  local_semantic_retrieval?: boolean;
}

export interface CacheStatus extends DependencyStatus {
  service?: string;
  type?: string;
  size: number;
  max_items: number;
  default_ttl_seconds: number;
  hits: number;
  misses: number;
  evictions: number;
  hit_rate: number;
}

export interface QueueStatus extends DependencyStatus {
  service?: string;
  type?: string;
  durable: boolean;
  workers: number;
  running_workers: number;
  queued_count: number;
  active_count: number;
  max_size: number;
  completed_count: number;
  failed_count: number;
}

export interface EventBusStatus extends DependencyStatus {
  service?: string;
  type?: string;
  channels: number;
  subscribers: number;
  published_count: number;
}

export interface LocalRuntimeHealth {
  cache: CacheStatus;
  queue: QueueStatus;
  event_bus: EventBusStatus;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  uptime_seconds: number;
  timestamp: string;
  dependencies: {
    database: DatabaseStatus;
    cache: CacheStatus;
    queue: QueueStatus;
    event_bus: EventBusStatus;
  };
}

export interface AIProviderStatus {
  slug: string;
  name: string;
  configured: boolean;
  model_configured: boolean;
  active_model: string | null;
  health:
    | "connected"
    | "configured"
    | "unconfigured"
    | "unavailable"
    | "authentication_failed"
    | "rate_limited"
    | "error";
  latency_ms?: number | null;
  last_success_at?: string | null;
  detail: string;
  checked_at: string;
}

export interface SystemStatusResponse {
  status: string;
  application: {
    name: string;
    version: string;
    environment: string;
    debug: boolean;
    uptime_seconds: number;
    timestamp: string;
  };
  infrastructure: {
    backend: DependencyStatus;
    database: DatabaseStatus;
    cache: CacheStatus;
    queue: QueueStatus;
    event_bus: EventBusStatus;
    websocket: {
      status: string;
      available: boolean;
      endpoint: string;
      detail: string;
    };
  };
  ai_providers: AIProviderStatus[];
  security: {
    jwt_algorithm: string;
    password_hashing: string;
    rate_limit_requests: number;
    rate_limit_window_seconds: number;
    cors_origins_count: number;
  };
  architecture: {
    phase: string;
    ai_mode: string;
    storage_mode?: string;
    runtime_mode?: string;
    agent_modules: string[];
  };
}

export interface WebSocketMonitorEvent {
  event: string;
  timestamp: string;
  data?: Record<string, unknown>;
}
