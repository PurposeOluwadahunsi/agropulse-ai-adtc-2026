"""
Shared test setup.

The tests never touch agropulse.db, never need Ollama and never download a
model. Heavy AI packages are replaced by empty stubs when not installed.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _stub(name: str, *submodules: str) -> None:
    if importlib.util.find_spec(name) is None:
        for module in (name, *(f"{name}.{s}" for s in submodules)):
            sys.modules[module] = MagicMock()


_stub("chromadb", "config")
_stub("sentence_transformers")
_stub("ollama")


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Point every database call at a fresh temporary file."""
    import db.migrations as migrations

    path = tmp_path / "test.db"
    monkeypatch.setattr(migrations, "DB_PATH", path)
    migrations.run_migrations()
    return path
