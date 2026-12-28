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


def _ensure_sqlite_columns(engine) -> None:
    """Apply lightweight additive column migrations for existing local SQLite databases."""
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as conn:
        cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(model_configurations)")).fetchall()
        }
        if cols and "groq_model" not in cols:
            conn.execute(
                text(
                    "ALTER TABLE model_configurations "
                    "ADD COLUMN groq_model VARCHAR(120) DEFAULT 'llama-3.3-70b-versatile'"
                )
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
