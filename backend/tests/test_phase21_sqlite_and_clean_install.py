"""Phase 21: Fresh SQLite clean-install, auth, isolation, backup/restore, semantic memory, and LangGraph checkpoint tests."""

from pathlib import Path
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.database.session import (
    backup_sqlite_db,
    check_database_health,
    close_db_engine,
    get_session_factory,
    init_sqlite_db,
    restore_sqlite_db,
)
from app.main import app
from app.memory.ingestion import MemoryIngestionEngine
from app.memory.retrieval import HybridRetrievalEngine
from app.memory.schemas import MemoryCreateRequest, MemorySearchRequest
from app.orchestration.checkpoint import SQLiteCheckpointSaver


@pytest.mark.asyncio
async def test_phase21_clean_sqlite_lifecycle_auth_memory_and_backup(tmp_path, monkeypatch):
    """Simulate a clean install with only SQLite in a fresh DATA_DIR."""
    data_dir = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    await close_db_engine()

    try:
        # 1. Fresh SQLite initialization + WAL + foreign keys
        await init_sqlite_db()
        db_file = data_dir / "agenthub.db"
        assert db_file.exists()

        health = await check_database_health(force=True)
        assert health["available"] is True
        assert health["type"] == "sqlite"
        assert health["journal_mode"].lower() == "wal"
        assert health["foreign_keys_enabled"] is True

        # 2. Real user registration & login persisted to SQLite
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            reg_res = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "clean_install@agenthub.dev",
                    "username": "clean_user",
                    "password": "StrongPassword123!",
                    "full_name": "Clean Install User",
                },
            )
            assert reg_res.status_code == 201
            user_id = reg_res.json()["id"]

            login_res = await client.post(
                "/api/v1/auth/login",
                json={"email": "clean_install@agenthub.dev", "password": "StrongPassword123!"},
            )
            assert login_res.status_code == 200
            token = login_res.json()["access_token"]
            assert token

            # Second user for tenant isolation
            reg2 = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "other_user@agenthub.dev",
                    "username": "other_user",
                    "password": "StrongPassword123!",
                },
            )
            assert reg2.status_code == 201
            other_id = reg2.json()["id"]

        # 3. Memory persistence in SQLite + local retrieval + user isolation
        ingestion = MemoryIngestionEngine()
        retrieval = HybridRetrievalEngine(ingestion=ingestion)
        async with get_session_factory()() as session:
            await ingestion.ingest(
                MemoryCreateRequest(
                    content="Prefer SQLite WAL mode for local AgentHub persistence",
                    memory_type="semantic",
                    project_key="proj-1",
                ),
                user_id=user_id,
                session=session,
            )

        # Simulate restart: clear in-memory records and close/reopen DB engine
        ingestion.clear()
        await close_db_engine()

        async with get_session_factory()() as session:
            results, mode_used, _ = await retrieval.search(
                MemorySearchRequest(query="SQLite WAL persistence", mode="hybrid", limit=5),
                user_id=user_id,
                session=session,
            )
            assert len(results) == 1
            assert "SQLite WAL mode" in results[0]["content"]
            assert mode_used in ("hybrid", "semantic", "keyword")

            # Tenant isolation: other_user must NOT see user_id's memory
            other_results, _, _ = await retrieval.search(
                MemorySearchRequest(query="SQLite WAL persistence", mode="hybrid", limit=5),
                user_id=other_id,
                session=session,
            )
            assert other_results == []

        # 4. Online SQLite backup and restore
        backup_file = tmp_path / "backups" / "agenthub_backup.db"
        out_backup = backup_sqlite_db(backup_file, source_path=db_file)
        assert out_backup.exists()
        assert out_backup.stat().st_size > 0
        restored = restore_sqlite_db(out_backup, target_path=tmp_path / "restored.db")
        assert restored.exists()
    finally:
        await close_db_engine()
        get_settings.cache_clear()


def test_phase21_langgraph_sqlite_checkpoint_persistence(tmp_path):
    """Verify LangGraph checkpoints persist to SQLite and survive saver re-instantiation."""
    cp_db = tmp_path / "checkpoints.db"
    saver1 = SQLiteCheckpointSaver(db_path=cp_db)
    cfg = {"configurable": {"thread_id": "thread-p21", "checkpoint_ns": ""}}
    checkpoint = {
        "v": 1,
        "id": "cp-1",
        "ts": "2026-12-09T00:00:00Z",
        "channel_values": {"step": "verified"},
        "channel_versions": {},
        "versions_seen": {},
        "pending_sends": [],
    }
    saved_cfg = saver1.put(cfg, checkpoint, {"source": "test", "step": 1}, {})
    saver1.put_writes(saved_cfg, [("output", "ok")], task_id="sub-1")

    # Simulate restart with a fresh SQLiteCheckpointSaver pointing to same file
    saver2 = SQLiteCheckpointSaver(db_path=cp_db)
    loaded = saver2.get_tuple({"configurable": {"thread_id": "thread-p21", "checkpoint_ns": ""}})
    assert loaded is not None
    assert loaded.checkpoint["id"] == "cp-1"
    assert loaded.checkpoint["channel_values"]["step"] == "verified"
    assert len(loaded.pending_writes) == 1
