"""Safe local SQLite backup and validation helpers."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def create_backup(db_path: Path, backup_dir: Path | None = None) -> Path:
    backup_dir = backup_dir or db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = backup_dir / f"ledger-{stamp}.db"
    if target.exists():
        target = backup_dir / f"ledger-{stamp}-{datetime.now().microsecond}.db"
    source = sqlite3.connect(str(db_path))
    destination = sqlite3.connect(str(target))
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def validate_backup(path: Path) -> None:
    """Reject arbitrary files before a restore can replace the live database."""
    con = sqlite3.connect(str(path))
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if integrity != "ok" or not {"users", "transactions"}.issubset(tables):
            raise ValueError("The selected file is not a valid Ledger backup.")
    finally:
        con.close()
