"""In-process async runtime primitives replacing Redis:
- LocalAsyncCache: bounded LRU + TTL in-memory cache
- LocalTaskQueue: asyncio bounded-concurrency worker queue with retries & deduplication (non-durable across restarts)
- LocalEventBus: asyncio in-process pub/sub event bus for task & WebSocket streams
"""

from __future__ import annotations

import asyncio
import json
import random
from collections import OrderedDict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import monotonic
from typing import Any, AsyncIterator, Awaitable, Callable

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("agenthub.local_runtime")


class LocalAsyncCache:
    """Bounded in-memory async cache with TTL expiration and LRU eviction."""

    def __init__(self, *, max_items: int | None = None, default_ttl: int | None = None) -> None:
        settings = get_settings()
        self._max_items = max_items or settings.CACHE_MAX_ITEMS
        self._default_ttl = default_ttl or settings.CACHE_DEFAULT_TTL_SECONDS
        self._store: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self._lock = asyncio.Lock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def _purge_expired_locked(self, now: float) -> None:
        expired_keys = [k for k, (_, exp) in self._store.items() if exp <= now]
        for k in expired_keys:
            self._store.pop(k, None)

    async def get_json(self, key: str) -> Any | None:
        now = monotonic()
        async with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None
            raw, expires_at = entry
            if expires_at <= now:
                self._store.pop(key, None)
                self._misses += 1
                return None
            self._store.move_to_end(key)
            self._hits += 1
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return None

    async def set_json(self, key: str, value: Any, *, ttl_seconds: int | None = None) -> bool:
        ttl = max(1, int(ttl_seconds or self._default_ttl))
        raw = json.dumps(value, default=str)
        now = monotonic()
        async with self._lock:
            self._purge_expired_locked(now)
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (raw, now + ttl)
            while len(self._store) > self._max_items:
                self._store.popitem(last=False)
                self._evictions += 1
        return True

    async def delete_key(self, key: str) -> bool:
        async with self._lock:
            return self._store.pop(key, None) is not None

    async def invalidate_prefix(self, prefix: str) -> int:
        async with self._lock:
            keys = [k for k in self._store if k.startswith(prefix)]
            for k in keys:
                self._store.pop(k, None)
            return len(keys)

    async def get_ttl(self, key: str) -> int | None:
        now = monotonic()
        async with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            _, expires_at = entry
            rem = int(expires_at - now)
            if rem <= 0:
                self._store.pop(key, None)
                return None
            return rem

    async def clear(self) -> None:
        async with self._lock:
            self._store.clear()

    def health_status(self) -> dict[str, Any]:
        now = monotonic()
        active_count = sum(1 for _, exp in self._store.values() if exp > now)
        total_lookups = self._hits + self._misses
        hit_rate = round(self._hits / total_lookups, 4) if total_lookups > 0 else 1.0
        return {
            "service": "cache",
            "type": "in_memory_lru_ttl",
            "status": "healthy",
            "available": True,
            "size": active_count,
            "max_items": self._max_items,
            "default_ttl_seconds": self._default_ttl,
            "hits": self._hits,
            "misses": self._misses,
            "evictions": self._evictions,
            "hit_rate": hit_rate,
            "detail": f"In-memory LRU+TTL cache operational ({active_count}/{self._max_items} items).",
        }


@dataclass
class QueuedJob:
    job_id: str
    dedupe_key: str | None
    coro_factory: Callable[[], Awaitable[Any]]
    max_retries: int = 2
    base_delay_seconds: float = 0.5
    attempt: int = 0
    enqueued_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class LocalTaskQueue:
    """Asyncio in-process task queue with bounded concurrency, retries, and deduplication.

    Note: In-process queue state is NOT durable across application restarts.
    """

    def __init__(self, *, workers: int | None = None, max_size: int | None = None) -> None:
        settings = get_settings()
        self._worker_count = workers or settings.QUEUE_WORKERS
        self._max_size = max_size or settings.QUEUE_MAX_SIZE
        self._queue: asyncio.Queue[QueuedJob | None] | None = None
        self._workers: list[asyncio.Task[None]] = []
        self._active_keys: set[str] = set()
        self._active_count = 0
        self._completed_count = 0
        self._failed_count = 0
        self._running = False
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        if self._running:
            return
        self._queue = asyncio.Queue(maxsize=self._max_size)
        self._running = True
        self._workers = [
            asyncio.create_task(self._worker_loop(idx), name=f"local-queue-worker-{idx}")
            for idx in range(self._worker_count)
        ]

    async def stop(self, *, timeout: float = 5.0) -> None:
        if not self._running:
            return
        self._running = False
        if self._queue is not None:
            for _ in self._workers:
                try:
                    self._queue.put_nowait(None)
                except asyncio.QueueFull:
                    pass
        if self._workers:
            _, pending = await asyncio.wait(self._workers, timeout=timeout)
            for task in pending:
                task.cancel()
        self._workers.clear()
        self._active_keys.clear()
        self._active_count = 0

    async def enqueue(
        self,
        job_id: str,
        coro_factory: Callable[[], Awaitable[Any]],
        *,
        dedupe_key: str | None = None,
        max_retries: int = 2,
        base_delay_seconds: float = 0.5,
    ) -> bool:
        """Enqueue a job if not already active/queued under dedupe_key."""
        if not self._running:
            await self.start()
        assert self._queue is not None

        async with self._lock:
            if dedupe_key and dedupe_key in self._active_keys:
                return False
            if dedupe_key:
                self._active_keys.add(dedupe_key)

        job = QueuedJob(
            job_id=job_id,
            dedupe_key=dedupe_key,
            coro_factory=coro_factory,
            max_retries=max_retries,
            base_delay_seconds=base_delay_seconds,
        )
        try:
            self._queue.put_nowait(job)
            return True
        except asyncio.QueueFull:
            if dedupe_key:
                async with self._lock:
                    self._active_keys.discard(dedupe_key)
            raise RuntimeError(f"Local task queue is full (max_size={self._max_size}).")

    async def _worker_loop(self, worker_idx: int) -> None:
        assert self._queue is not None
        while self._running:
            job = await self._queue.get()
            if job is None:
                self._queue.task_done()
                break
            self._active_count += 1
            try:
                while True:
                    try:
                        await job.coro_factory()
                        self._completed_count += 1
                        break
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        job.attempt += 1
                        if job.attempt > job.max_retries:
                            self._failed_count += 1
                            logger.warning(
                                "Local queue job=%s failed after %d attempts: %s",
                                job.job_id,
                                job.attempt,
                                exc,
                            )
                            break
                        backoff = job.base_delay_seconds * (2 ** (job.attempt - 1)) + random.uniform(0, 0.2)
                        await asyncio.sleep(backoff)
            finally:
                self._active_count = max(0, self._active_count - 1)
                if job.dedupe_key:
                    async with self._lock:
                        self._active_keys.discard(job.dedupe_key)
                self._queue.task_done()

    def health_status(self) -> dict[str, Any]:
        queued = self._queue.qsize() if self._queue is not None else 0
        running_workers = sum(1 for t in self._workers if not t.done())
        return {
            "service": "queue",
            "type": "asyncio_in_process",
            "status": "healthy" if self._running or running_workers == 0 else "degraded",
            "available": True,
            "durable": False,
            "workers": self._worker_count,
            "running_workers": running_workers,
            "queued_count": queued,
            "active_count": self._active_count,
            "max_size": self._max_size,
            "completed_count": self._completed_count,
            "failed_count": self._failed_count,
            "detail": (
                f"Asyncio in-process queue ready ({self._worker_count} workers, "
                f"{queued} queued, non-durable across restarts)."
            ),
        }


class LocalEventBus:
    """In-process asyncio pub/sub event bus with task-specific channels and safe subscriber cleanup."""

    def __init__(self, *, max_queue_size: int = 200) -> None:
        self._channels: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._max_queue_size = max_queue_size
        self._published_count = 0

    @asynccontextmanager
    async def subscribe(self, channel: str) -> AsyncIterator[asyncio.Queue[dict[str, Any]]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self._max_queue_size)
        subs = self._channels.setdefault(channel, set())
        subs.add(q)
        try:
            yield q
        finally:
            subs.discard(q)
            if not subs:
                self._channels.pop(channel, None)

    async def publish(self, channel: str, payload: dict[str, Any]) -> int:
        self._published_count += 1
        subs = self._channels.get(channel)
        if not subs:
            return 0
        delivered = 0
        stale: list[asyncio.Queue[dict[str, Any]]] = []
        for q in list(subs):
            try:
                if q.full():
                    # Drop oldest event so slow consumers never stall producers
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(payload)
                delivered += 1
            except Exception:
                stale.append(q)
        for q in stale:
            subs.discard(q)
        return delivered

    def health_status(self) -> dict[str, Any]:
        total_subs = sum(len(s) for s in self._channels.values())
        return {
            "service": "event_bus",
            "type": "asyncio_in_process",
            "status": "healthy",
            "available": True,
            "channels": len(self._channels),
            "subscribers": total_subs,
            "published_count": self._published_count,
            "detail": f"In-process event bus operational ({len(self._channels)} active channel(s), {total_subs} subscriber(s)).",
        }


local_cache = LocalAsyncCache()
local_task_queue = LocalTaskQueue()
local_event_bus = LocalEventBus()
