"""
Backup and restore of agropulse.db.

SQLite keeps recent changes in a separate -wal file, so copying agropulse.db
alone can lose data. Everything here uses SQLite's own backup function, which
reads a consistent copy while the application is running.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import db.migrations as migrations

logger = logging.getLogger(__name__)

BACKUP_DIR = Path(__file__).resolve().parent.parent / "backups"

# A file without these tables is not an AgroPulse database.
REQUIRED_TABLES = {
    "sessions", "farm_log", "livestock", "mortality", "feed_inventory",
    "medication", "vaccination", "egg_production",
}


class BackupError(RuntimeError):
    """A backup or restore that did not happen, with a message for the user."""


def _open_read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table});")}


def _free_path(folder: Path, prefix: str) -> Path:
    """Reserve a new file name. An existing file is never reused."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for n in range(1000):
        path = folder / f"{prefix}_{stamp}{f'_{n}' if n else ''}.db"
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            return path
        except FileExistsError:
            continue
    raise BackupError("No free backup file name was found.")


def check_backup(path: Path | str) -> None:
    """Raise BackupError unless the file is a complete AgroPulse database."""
    path = Path(path)
    if not path.is_file():
        raise BackupError(f"Backup file not found: {path}")
    try:
        with closing(_open_read_only(path)) as conn, closing(migrations.get_connection()) as live:
            if conn.execute("PRAGMA integrity_check;").fetchone()[0] != "ok":
                raise BackupError("The backup file is damaged.")
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';")}
            missing = REQUIRED_TABLES - tables
            if not missing:
                missing = {t for t in REQUIRED_TABLES if _columns(live, t) - _columns(conn, t)}
            if missing:
                raise BackupError(f"This is not a compatible AgroPulse backup. Problem with: {', '.join(sorted(missing))}.")
    except sqlite3.Error as exc:
        raise BackupError("The file is not a readable SQLite database.") from exc


def create_backup(folder: Path | str | None = None, prefix: str = "agropulse") -> Path:
    """
    Write a new, checked backup and return its path.

    The live database is only read. An incomplete backup is removed, and an
    existing backup is never overwritten.
    """
    if not migrations.DB_PATH.exists():
        raise BackupError("There is no farm database to back up yet.")
    folder = Path(folder) if folder else BACKUP_DIR
    target: Path | None = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        target = _free_path(folder, prefix)
        with closing(migrations.get_connection()) as source, closing(sqlite3.connect(str(target))) as copy:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE;")      # One self-contained file
        check_backup(target)
        return target
    except (OSError, sqlite3.Error, BackupError) as exc:
        if target is not None:
            target.unlink(missing_ok=True)
        if isinstance(exc, BackupError):
            raise
        logger.exception("Backup failed")
        raise BackupError("The backup could not be written. Check the disk space and folder permissions.") from exc


def list_backups(folder: Path | str | None = None) -> list[Path]:
    """Backups, newest first."""
    folder = Path(folder) if folder else BACKUP_DIR
    return sorted(folder.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True) if folder.is_dir() else []


def restore_backup(path: Path | str, folder: Path | str | None = None) -> Path | None:
    """
    Replace the farm records with those in a backup.

    The backup is checked first, and the current records are backed up before
    anything changes. Returns the path of that safety copy, or None when there
    was no database to protect.
    """
    path = Path(path)
    if path.exists() and migrations.DB_PATH.exists() and path.resolve() == migrations.DB_PATH.resolve():
        raise BackupError("That file is the live database, not a backup.")
    had_data = migrations.DB_PATH.exists()
    migrations.run_migrations()
    check_backup(path)
    safety = create_backup(folder, prefix="before_restore") if had_data else None
    try:
        # SQLite writes the copy in one transaction: a failure leaves the old data.
        with closing(_open_read_only(path)) as source, closing(migrations.get_connection()) as live:
            source.backup(live)
    except sqlite3.Error as exc:
        logger.exception("Restore failed")
        raise BackupError("The restore failed. Close AgroPulse AI and try again. Your current records are unchanged.") from exc
    migrations.run_migrations()
    return safety
