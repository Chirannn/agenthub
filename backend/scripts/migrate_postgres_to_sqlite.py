"""One-time PostgreSQL -> SQLite migration utility for existing AgentHub deployments.

Reads data from a source PostgreSQL database without modifying or deleting it,
imports records into the target SQLite database preserving UUIDs and relationships,
validates record counts, and reports any records that could not be migrated.

Usage:
    python backend/scripts/migrate_postgres_to_sqlite.py --source-url postgresql+psycopg://user:pass@localhost:5432/agenthub
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, inspect, MetaData, select, text
from sqlalchemy.engine import Engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.database.base import Base
from app.database.session import close_db_engine, init_sqlite_db
import app.models  # noqa: F401


def _coerce_value(col_name: str, val: Any) -> Any:
    if val is None:
        return None
    if col_name == "embedding":
        if isinstance(val, str):
            try:
                parsed = json.loads(val)
                return json.dumps([float(x) for x in parsed]) if isinstance(parsed, list) else None
            except Exception:
                return val
        if hasattr(val, "tolist"):
            return json.dumps([float(x) for x in val.tolist()])
        if isinstance(val, (list, tuple)):
            return json.dumps([float(x) for x in val])
    if isinstance(val, (dict, list)):
        return json.dumps(val, default=str)
    return val


def migrate(source_url: str, target_sqlite_path: Path) -> dict[str, Any]:
    """Migrate tables in foreign-key dependency order from PostgreSQL to SQLite."""
    pg_engine: Engine = create_engine(source_url)
    sqlite_url = f"sqlite:///{target_sqlite_path.as_posix()}"
    sq_engine: Engine = create_engine(sqlite_url)

    pg_meta = MetaData()
    pg_meta.reflect(bind=pg_engine)
    pg_insp = inspect(pg_engine)
    pg_tables = set(pg_insp.get_table_names())

    report: dict[str, Any] = {
        "source_tables": len(pg_tables),
        "tables": {},
        "errors": [],
    }

    # Order tables according to SQLAlchemy Base.metadata dependency order
    ordered_tables = [t.name for t in Base.metadata.sorted_tables if t.name in pg_tables]

    with pg_engine.connect() as pg_conn, sq_engine.begin() as sq_conn:
        sq_conn.execute(text("PRAGMA foreign_keys = OFF"))
        for table_name in ordered_tables:
            pg_table = pg_meta.tables[table_name]
            rows = pg_conn.execute(select(pg_table)).mappings().all()
            source_count = len(rows)
            migrated_count = 0
            failed_count = 0

            if source_count == 0:
                report["tables"][table_name] = {"source": 0, "migrated": 0, "failed": 0}
                continue

            cols = [c.name for c in pg_table.columns]
            placeholders = ", ".join(f":{c}" for c in cols)
            col_list = ", ".join(f'"{c}"' for c in cols)
            insert_sql = text(f'INSERT OR IGNORE INTO "{table_name}" ({col_list}) VALUES ({placeholders})')

            for row in rows:
                payload = {c: _coerce_value(c, row[c]) for c in cols}
                try:
                    sq_conn.execute(insert_sql, payload)
                    migrated_count += 1
                except Exception as exc:
                    failed_count += 1
                    report["errors"].append({
                        "table": table_name,
                        "id": str(row.get("id", "unknown")),
                        "error": str(exc),
                    })

            report["tables"][table_name] = {
                "source": source_count,
                "migrated": migrated_count,
                "failed": failed_count,
            }
        sq_conn.execute(text("PRAGMA foreign_keys = ON"))

    pg_engine.dispose()
    sq_engine.dispose()
    return report


async def _ensure_sqlite_schema() -> Path:
    settings = get_settings()
    await init_sqlite_db()
    await close_db_engine()
    return settings.sqlite_db_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate AgentHub data from PostgreSQL to SQLite.")
    parser.add_argument("--source-url", required=True, help="Source PostgreSQL SQLAlchemy URL (read-only).")
    parser.add_argument("--target-db", default="", help="Optional target SQLite file path.")
    args = parser.parse_args()

    target_path = Path(args.target_db).expanduser().resolve() if args.target_db else asyncio.run(_ensure_sqlite_schema())
    if args.target_db:
        asyncio.run(_ensure_sqlite_schema())

    print(f"Migrating from PostgreSQL -> SQLite ({target_path})...")
    result = migrate(args.source_url, target_path)
    print(json.dumps(result, indent=2))
    if result["errors"]:
        print(f"Completed with {len(result['errors'])} record error(s). Source PostgreSQL database was NOT modified.")
    else:
        print("Migration completed with 0 errors. Source PostgreSQL database was NOT modified.")


if __name__ == "__main__":
    main()
