"""Initialize the local SQLite database schema for AgentHub."""

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.database.session import close_db_engine, init_sqlite_db


async def main() -> None:
    settings = get_settings()
    await init_sqlite_db()
    await close_db_engine()
    print(f"SQLite database initialized at: {settings.sqlite_db_path}")


if __name__ == "__main__":
    asyncio.run(main())
