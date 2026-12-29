"""SQLite database engine and session management for Worklet."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from worklet.config import get_settings


class Base(DeclarativeBase):
    """Base SQLAlchemy declarative class."""


_engine = None
_SessionLocal = None


def get_engine(db_url: str | None = None):
    """Create or return the singleton SQLAlchemy engine."""
    global _engine, _SessionLocal
    url = db_url or get_settings().db_url
    if _engine is None or str(_engine.url) != url:
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_engine(url, connect_args=connect_args, future=True)

        if url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _set_sqlite_pragma(dbapi_connection, connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

        _SessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=_engine, expire_on_commit=False
        )
    return _engine


def reset_engine() -> None:
    """Dispose the engine (used in test isolation)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


SCHEMA_VERSION = "2.0.0"

_SQLITE_COLUMN_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "model_configurations": [
        ("groq_model", "VARCHAR(120) DEFAULT 'llama-3.3-70b-versatile'"),
        ("openai_compat_base_url", "VARCHAR(255) DEFAULT 'https://api.groq.com/openai/v1'"),
        ("openai_compat_model", "VARCHAR(120) DEFAULT 'llama-3.3-70b-versatile'"),
        ("openai_compat_api_key_env", "VARCHAR(64) DEFAULT 'GROQ_API_KEY'"),
    ],
    "workflows": [
        ("needs_consent", "BOOLEAN DEFAULT 0"),
        ("permissions_hash", "VARCHAR(64)"),
    ],
    "workflow_packages": [
        ("package_format", "VARCHAR(20) DEFAULT 'worklet'"),
        ("permissions_hash", "VARCHAR(64)"),
        ("pending_consent", "BOOLEAN DEFAULT 0"),
    ],
    "execution_runs": [
        ("is_dry_run", "BOOLEAN DEFAULT 0"),
        ("language", "VARCHAR(8) DEFAULT 'en'"),
        ("risk_summary", "JSON DEFAULT '{}'"),
        ("needs_input_json", "JSON"),
        ("context_report_id", "VARCHAR(32)"),
        ("chain_run_id", "VARCHAR(32)"),
        ("blocked_events_count", "INTEGER DEFAULT 0"),
    ],
    "execution_operations": [
        ("risk_tier", "VARCHAR(16) DEFAULT 'medium'"),
        ("approved", "BOOLEAN"),
        ("high_risk_confirmed", "BOOLEAN DEFAULT 0"),
        ("is_undoable", "BOOLEAN DEFAULT 1"),
        ("version_flag", "VARCHAR(120)"),
        ("file_sha256", "VARCHAR(64)"),
    ],
    "undo_journals": [
        ("created_file_sha256", "VARCHAR(64)"),
        ("modified_by_user_warning", "BOOLEAN DEFAULT 0"),
    ],
}


def _ensure_sqlite_columns(engine) -> None:
    """Apply lightweight additive column migrations and record schema version marker."""
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as conn:
        for table, columns in _SQLITE_COLUMN_MIGRATIONS.items():
            cols = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            if not cols:
                continue
            for col_name, col_def in columns:
                if col_name not in cols:
                    conn.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
                    )
        conn.execute(
            text(
                "INSERT INTO schema_meta (key, value, updated_at) "
                "VALUES ('schema_version', :ver, CURRENT_TIMESTAMP) "
                "ON CONFLICT(key) DO UPDATE SET value = :ver, updated_at = CURRENT_TIMESTAMP"
            ),
            {"ver": SCHEMA_VERSION},
        )


def init_db(db_url: str | None = None) -> None:
    """Initialize all database tables."""
    from worklet.models import db_models  # noqa: F401

    engine = get_engine(db_url)
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns(engine)


def get_session_factory(db_url: str | None = None) -> sessionmaker[Session]:
    get_engine(db_url)
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope(db_url: str | None = None) -> Iterator[Session]:
    """Context manager for transactional database work in engine/CLI."""
    SessionLocal = get_session_factory(db_url)
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
