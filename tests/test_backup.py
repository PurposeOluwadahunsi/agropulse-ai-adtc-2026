"""Backup and restore. The live database here is always a temporary file."""

import sqlite3
import sys

import pytest

import db.backup as backup
import farm.db as fdb
from conftest import ROOT
from db.backup import BackupError, create_backup, list_backups, restore_backup
from db.migrations import get_connection


def _birds():
    return {f["bird_type"]: f["quantity"] for f in fdb.ls_all()}


def _add(name, quantity=1):
    fdb.ls_add(name, "", quantity, 1, "", "2026-01-01", "", "")


def test_backup_includes_changes_still_in_the_wal_file(temp_db):
    open_elsewhere = get_connection()                 # keeps the WAL from being merged
    _add("Layers", 10)
    assert temp_db.with_name("test.db-wal").stat().st_size > 0
    path = create_backup()
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT bird_type, quantity FROM livestock").fetchall() == [("Layers", 10)]
    open_elsewhere.close()
    assert _birds() == {"Layers": 10}


def test_backups_never_overwrite_each_other():
    paths = {create_backup() for _ in range(5)}
    assert len(paths) == 5 == len(list_backups())
    assert not [p for p in backup.BACKUP_DIR.iterdir() if p.suffix != ".db"]


def test_restore_replaces_records_and_keeps_a_safety_copy():
    _add("Layers", 10)
    saved = create_backup()
    _add("Broilers", 99)

    safety = restore_backup(saved)
    assert _birds() == {"Layers": 10}
    restore_backup(safety)
    assert _birds() == {"Layers": 10, "Broilers": 99}


@pytest.mark.parametrize("content", [b"", b"not a database" * 100])
def test_bad_files_are_refused(tmp_path, content):
    _add("Layers", 10)
    bad = tmp_path / "bad.db"
    bad.write_bytes(content)
    with pytest.raises(BackupError):
        restore_backup(bad)
    assert _birds() == {"Layers": 10}


def test_other_databases_are_refused(tmp_path):
    _add("Layers", 10)
    other = tmp_path / "other.db"
    with sqlite3.connect(other) as conn:
        conn.execute("CREATE TABLE songs (id)")
    with pytest.raises(BackupError, match="not a compatible"):
        restore_backup(other)
    assert _birds() == {"Layers": 10}


def test_damaged_backup_is_refused():
    for i in range(300):
        _add(f"Group {i}" + "x" * 200)
    saved = create_backup()
    data  = bytearray(saved.read_bytes())
    data[len(data) // 2: len(data) // 2 + 8192] = b"\xff" * 8192
    saved.write_bytes(data)
    with pytest.raises(BackupError):
        restore_backup(saved)
    assert len(_birds()) == 300


def test_missing_and_live_files_are_refused(temp_db, tmp_path):
    with pytest.raises(BackupError, match="not found"):
        restore_backup(tmp_path / "missing.db")
    with pytest.raises(BackupError, match="live database"):
        restore_backup(temp_db)


def test_failed_backup_leaves_nothing_behind(monkeypatch):
    def damaged(path):
        raise BackupError("The backup file is damaged.")
    monkeypatch.setattr(backup, "check_backup", damaged)
    with pytest.raises(BackupError):
        create_backup()
    assert list_backups() == []


def test_command_line(capsys, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import backup_database as cli

    _add("Layers", 10)
    assert cli.main(["create"]) == 0
    saved = list_backups()[0]
    assert cli.main(["list"]) == 0
    assert saved.name in capsys.readouterr().out
    _add("Broilers", 5)

    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    assert cli.main(["restore", str(saved)]) == 1
    assert "Broilers" in _birds()
    assert cli.main(["restore", str(saved), "--yes"]) == 0
    assert _birds() == {"Layers": 10}
    assert cli.main(["restore", "nothing.db", "--yes"]) == 1
