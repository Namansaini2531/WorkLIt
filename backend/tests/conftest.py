"""Pytest fixtures providing isolated temp data dirs and SQLite databases per test."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from worklet.config import reset_settings_cache
from worklet.database import init_db, reset_engine, session_scope
from worklet.engine.templates import seed_defaults


@pytest.fixture()
def isolated_worklet_env(tmp_path: Path, monkeypatch):
    """Set up a completely fresh Worklet data directory and SQLite DB."""
    data_dir = tmp_path / "worklet_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("WORKLET_DATA_DIR", str(data_dir))
    monkeypatch.setenv("WORKLET_DATABASE_URL", f"sqlite:///{(data_dir / 'test.db').as_posix()}")
    monkeypatch.setenv("WORKLET_AI_PROVIDER", "fallback")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    reset_settings_cache()
    reset_engine()
    init_db()
    with session_scope() as db:
        seed_defaults(db)

    yield tmp_path

    reset_engine()
    reset_settings_cache()
