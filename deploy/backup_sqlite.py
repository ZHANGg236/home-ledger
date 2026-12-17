"""SQLite 在线备份 + 保留 14 天。

容器内执行：
    docker compose exec -T app python deploy/backup_sqlite.py
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(os.getenv("HOMELEDGER_DB", "/data/home_ledger.db"))
BACKUP_DIR = Path(os.getenv("HOMELEDGER_BACKUP_DIR", "/data/backups"))
KEEP_DAYS = int(os.getenv("HOMELEDGER_BACKUP_KEEP_DAYS", "14"))


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"database not found: {DB_PATH}")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    destination = BACKUP_DIR / f"home_ledger-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    source = sqlite3.connect(str(DB_PATH))
    target = sqlite3.connect(str(destination))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    cutoff = datetime.now() - timedelta(days=KEEP_DAYS)
    for item in BACKUP_DIR.glob("home_ledger-*.db"):
        try:
            if datetime.fromtimestamp(item.stat().st_mtime) < cutoff:
                item.unlink()
        except OSError:
            pass
    print(f"backup created: {destination}")


if __name__ == "__main__":
    main()
