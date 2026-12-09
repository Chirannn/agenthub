"""SQLite async engine, session lifecycle, WAL pragmas, backup/restore, and health checks."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator
from pathlib import Path
from time import monotonic, perf_counter
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_db_unavailable_until: float = 0.0
_last_db_failure_payload: dict[str, Any] | None = None


def is_db_recently_unavailable() -> bool:
    """Return True during the brief negative-cache window after a DB connection failure."""
    if get_settings().APP_ENV == "test":
        return False
    return monotonic() < _db_unavailable_until


def mark_db_unavailable(
    payload: dict[str, Any] | None = None,
    *,
    ttl_seconds: float = 15.0,
) -> None:
    """Cache unreachable database state briefly."""
    global _db_unavailable_until, _last_db_failure_payload
    if get_settings().APP_ENV == "test":
        return
    _db_unavailable_until = monotonic() + ttl_seconds
    if payload is not None:
        _last_db_failure_payload = dict(payload)


def clear_db_unavailable() -> None:
    """Reset cached DB unavailability after a verified connection succeeds."""
    global _db_unavailable_until, _last_db_failure_payload
    _db_unavailable_until = 0.0
    _last_db_failure_payload = None


def _extract_sqlite_file(url: str) -> Path | None:
    if not url.startswith("sqlite"):
        return None
    raw = url.split("///", 1)[-1] if "///" in url else ""
    if not raw or raw == ":memory:":
        return None
    return Path(raw)


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """Enable foreign keys, WAL journal mode, and busy_timeout on every SQLite connection."""
    settings = get_settings()
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA journal_mode = WAL")
        cursor.execute("PRAGMA synchronous = NORMAL")
        cursor.execute(f"PRAGMA busy_timeout = {int(settings.SQLITE_BUSY_TIMEOUT_MS)}")
        cursor.execute("PRAGMA temp_store = MEMORY")
    finally:
        cursor.close()


def get_engine() -> AsyncEngine:
    """Create or return the singleton async SQLAlchemy engine for SQLite."""
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.resolved_database_url
        db_file = _extract_sqlite_file(url)
        if db_file is not None:
            db_file.parent.mkdir(parents=True, exist_ok=True)

        connect_args: dict[str, Any] = {}
        if url.startswith("sqlite"):
            connect_args["timeout"] = settings.SQLITE_BUSY_TIMEOUT_MS / 1000.0
            connect_args["check_same_thread"] = False

        _engine = create_async_engine(
            url,
            pool_pre_ping=True,
            echo=False,
            connect_args=connect_args,
        )
        if url.startswith("sqlite"):
            event.listen(_engine.sync_engine, "connect", _configure_sqlite_pragmas)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def init_sqlite_db() -> None:
    """Create all SQLAlchemy tables in SQLite if they do not exist yet."""
    from app.database.base import Base
    import app.models  # noqa: F401 - ensure all ORM models are registered

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    clear_db_unavailable()


def backup_sqlite_db(dest_path: Path | str, *, source_path: Path | str | None = None) -> Path:
    """Create a consistent online backup of the SQLite database using sqlite3.backup()."""
    settings = get_settings()
    src = Path(source_path) if source_path else (_extract_sqlite_file(settings.resolved_database_url) or settings.sqlite_db_path)
    if not src.exists():
        raise FileNotFoundError(f"Source SQLite database not found: {src}")
    dst = Path(dest_path).expanduser().resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(src)) as src_conn, sqlite3.connect(str(dst)) as dst_conn:
        src_conn.backup(dst_conn)
    return dst


def restore_sqlite_db(src_backup_path: Path | str, *, target_path: Path | str | None = None) -> Path:
    """Restore a SQLite database from a backup file safely using sqlite3.backup()."""
    settings = get_settings()
    src = Path(src_backup_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"Backup SQLite file not found: {src}")
    dst = Path(target_path) if target_path else (_extract_sqlite_file(settings.resolved_database_url) or settings.sqlite_db_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(src)) as src_conn, sqlite3.connect(str(dst)) as dst_conn:
        src_conn.backup(dst_conn)
    return dst


async def close_db_engine() -> None:
    """Dispose the database connection pool cleanly on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def check_database_health(*, force: bool = False) -> dict[str, Any]:
    """Verify SQLite connectivity, WAL journal mode, foreign keys, and local semantic readiness."""
    settings = get_settings()
    if (
        not force
        and settings.APP_ENV != "test"
        and is_db_recently_unavailable()
        and _last_db_failure_payload is not None
    ):
        cached = dict(_last_db_failure_payload)
        cached["latency_ms"] = 0.0
        return cached

    started = perf_counter()
    try:
        async def _probe() -> tuple[str, bool]:
            engine = get_engine()
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                jm_res = await conn.execute(text("PRAGMA journal_mode"))
                fk_res = await conn.execute(text("PRAGMA foreign_keys"))
                journal_mode = str(jm_res.scalar_one_or_none() or "unknown")
                fk_enabled = bool(fk_res.scalar_one_or_none())
                return journal_mode, fk_enabled

        if settings.APP_ENV != "test":
            journal_mode, fk_enabled = await asyncio.wait_for(_probe(), timeout=2.0)
        else:
            journal_mode, fk_enabled = await _probe()

        latency_ms = round((perf_counter() - started) * 1000, 2)
        db_file = _extract_sqlite_file(settings.resolved_database_url)
        size_bytes = db_file.stat().st_size if db_file and db_file.exists() else 0
        clear_db_unavailable()
        return {
            "service": "sqlite",
            "type": "sqlite",
            "status": "connected",
            "available": True,
            "latency_ms": latency_ms,
            "journal_mode": journal_mode,
            "foreign_keys_enabled": fk_enabled,
            "database_path": str(db_file) if db_file else ":memory:",
            "size_bytes": size_bytes,
            "local_semantic_retrieval": True,
            "detail": f"SQLite operational (journal={journal_mode}, foreign_keys={'ON' if fk_enabled else 'OFF'}).",
        }
    except Exception as exc:
        latency_ms = round((perf_counter() - started) * 1000, 2)
        logger.warning("SQLite database health check failed: %s", exc)
        detail = str(exc) or type(exc).__name__
        payload = {
            "service": "sqlite",
            "type": "sqlite",
            "status": "unavailable",
            "available": False,
            "latency_ms": latency_ms,
            "journal_mode": None,
            "foreign_keys_enabled": False,
            "database_path": None,
            "size_bytes": 0,
            "local_semantic_retrieval": False,
            "detail": detail,
        }
        mark_db_unavailable(payload)
        return payload
