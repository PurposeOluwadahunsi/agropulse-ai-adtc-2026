"""
Shared test setup.

The tests never touch agropulse.db, never need Ollama and never download a
model. The AI packages are imported by the application only when used, and are
replaced here by small fakes where a test needs them.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Point every database call at a fresh temporary file."""
    import db.backup as backup
    import db.migrations as migrations

    path = tmp_path / "test.db"
    monkeypatch.setattr(migrations, "DB_PATH", path)
    monkeypatch.setattr(backup, "BACKUP_DIR", tmp_path / "backups")
    migrations.run_migrations()
    return path


@pytest.fixture(autouse=True)
def no_shared_index(monkeypatch, tmp_path):
    """No test may open the real knowledge index."""
    import core.rag as rag

    monkeypatch.setattr(rag, "_collection", None)
    monkeypatch.setattr(rag, "VECTORSTORE_PATH", tmp_path / "vectorstore")
