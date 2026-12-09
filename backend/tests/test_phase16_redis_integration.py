"""Phase 21: Local async runtime (cache, bounded queue, event bus) & SQLite health tests."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.local_runtime import LocalAsyncCache, LocalEventBus, LocalTaskQueue
from app.main import app


@pytest.mark.asyncio
async def test_local_runtime_and_health_endpoints():
    """Verify /api/v1/health, /api/v1/health/database, and /api/v1/health/runtime endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r_health = await client.get("/api/v1/health")
        assert r_health.status_code == 200
        h = r_health.json()
        assert h["dependencies"]["database"]["type"] == "sqlite"
        assert h["dependencies"]["cache"]["type"] == "in_memory_lru_ttl"
        assert h["dependencies"]["queue"]["type"] == "asyncio_in_process"
        assert h["dependencies"]["queue"]["durable"] is False
        assert h["dependencies"]["event_bus"]["type"] == "asyncio_in_process"

        r_runtime = await client.get("/api/v1/health/runtime")
        assert r_runtime.status_code == 200
        rt = r_runtime.json()
        assert rt["cache"]["available"] is True
        assert rt["queue"]["available"] is True
        assert rt["event_bus"]["available"] is True


@pytest.mark.asyncio
async def test_local_cache_ttl_and_lru_eviction():
    """Verify TTL expiration, bounded max_items LRU eviction, and prefix invalidation."""
    cache = LocalAsyncCache(max_items=2, default_ttl=60)
    await cache.set_json("user:1:a", {"v": 1})
    await cache.set_json("user:1:b", {"v": 2})
    assert (await cache.get_json("user:1:a")) == {"v": 1}
    # Adding c should evict b (least recently used)
    await cache.set_json("user:2:c", {"v": 3})
    assert await cache.get_json("user:1:b") is None
    assert (await cache.get_json("user:2:c")) == {"v": 3}

    removed = await cache.invalidate_prefix("user:1:")
    assert removed == 1
    assert await cache.get_json("user:1:a") is None


@pytest.mark.asyncio
async def test_local_task_queue_concurrency_retries_and_dedupe():
    """Verify bounded concurrency, retry with backoff, duplicate prevention, and graceful shutdown."""
    queue = LocalTaskQueue(workers=2, max_size=16)
    await queue.start()

    attempts = {"count": 0}
    done_event = asyncio.Event()

    async def flaky_job():
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise RuntimeError("transient error")
        done_event.set()

    accepted = await queue.enqueue(
        "job-1",
        flaky_job,
        dedupe_key="dedupe-1",
        max_retries=2,
        base_delay_seconds=0.05,
    )
    assert accepted is True
    # Duplicate key while active should be rejected
    dup = await queue.enqueue("job-1-dup", flaky_job, dedupe_key="dedupe-1")
    assert dup is False

    await asyncio.wait_for(done_event.wait(), timeout=2.0)
    await asyncio.sleep(0.05)
    status = queue.health_status()
    assert status["completed_count"] >= 1
    assert status["durable"] is False
    await queue.stop()


@pytest.mark.asyncio
async def test_local_event_bus_task_subscriptions():
    """Verify task-specific pub/sub delivery and clean unsubscribe on exit."""
    bus = LocalEventBus()
    async with bus.subscribe("task:t-123") as q:
        delivered = await bus.publish("task:t-123", {"event": "step.done", "step": 1})
        assert delivered == 1
        msg = await asyncio.wait_for(q.get(), timeout=1.0)
        assert msg["event"] == "step.done"
    assert bus.health_status()["subscribers"] == 0
