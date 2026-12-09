"""SQLite online backup and restore CLI utility for AgentHub."""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.database.session import backup_sqlite_db, restore_sqlite_db


def main() -> None:
    parser = argparse.ArgumentParser(description="Backup or restore the AgentHub SQLite database.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--backup", nargs="?", const="auto", help="Create a backup (optional destination path).")
    group.add_argument("--restore", metavar="SOURCE_PATH", help="Restore SQLite database from a backup file.")
    args = parser.parse_args()

    settings = get_settings()
    if args.backup is not None:
        if args.backup == "auto":
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            dest = settings.resolved_data_dir / "backups" / f"agenthub_{stamp}.db"
        else:
            dest = Path(args.backup)
        out = backup_sqlite_db(dest)
        print(f"Backup created successfully: {out}")
    elif args.restore:
        out = restore_sqlite_db(args.restore)
        print(f"Database restored successfully to: {out}")


if __name__ == "__main__":
    main()
