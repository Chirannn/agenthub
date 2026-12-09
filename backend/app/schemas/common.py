"""Shared Pydantic response schemas."""

from pydantic import BaseModel


class DependencyStatus(BaseModel):
    """Availability report for a backing infrastructure component."""

    status: str
    available: bool
    latency_ms: float | None = None
    detail: str


class DatabaseStatus(DependencyStatus):
    """SQLite database availability and local semantic retrieval details."""

    service: str = "sqlite"
    type: str = "sqlite"
    journal_mode: str | None = None
    foreign_keys_enabled: bool = True
    database_path: str | None = None
    size_bytes: int = 0
    local_semantic_retrieval: bool = True


class CacheStatus(DependencyStatus):
    """In-memory LRU+TTL cache status."""

    service: str = "cache"
    type: str = "in_memory_lru_ttl"
    size: int = 0
    max_items: int = 2048
    default_ttl_seconds: int = 300
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    hit_rate: float = 1.0


class QueueStatus(DependencyStatus):
    """Asyncio in-process task queue status (non-durable across restarts)."""

    service: str = "queue"
    type: str = "asyncio_in_process"
    durable: bool = False
    workers: int = 4
    running_workers: int = 0
    queued_count: int = 0
    active_count: int = 0
    max_size: int = 256
    completed_count: int = 0
    failed_count: int = 0


class EventBusStatus(DependencyStatus):
    """In-process pub/sub event bus status."""

    service: str = "event_bus"
    type: str = "asyncio_in_process"
    channels: int = 0
    subscribers: int = 0
    published_count: int = 0
