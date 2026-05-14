"""SQLAlchemy engine + session management.

Engine creation is lazy so tests can swap ``DATABASE_URL`` and call
:func:`reset_engine` to start fresh.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Shared declarative base for every ORM entity."""


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _ensure_engine() -> None:
    """Lazily build the engine the first time it is needed."""
    global _engine, _SessionLocal
    if _engine is not None:
        return
    settings = get_settings()
    connect_args = (
        {"check_same_thread": False}
        if settings.database_url.startswith("sqlite")
        else {}
    )
    _engine = create_engine(
        settings.database_url,
        echo=False,
        future=True,
        connect_args=connect_args,
    )
    _SessionLocal = sessionmaker(
        bind=_engine, autoflush=False, autocommit=False, future=True
    )


def reset_engine() -> None:
    """Drop the cached engine — primarily for tests that switch databases."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def init_db() -> None:
    """Create all tables. SQLite-friendly; no migrations needed for a PoC."""
    # Importing entities registers them on ``Base.metadata``.
    from app.models import entities  # noqa: F401

    _ensure_engine()
    assert _engine is not None
    Base.metadata.create_all(bind=_engine)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional session — commits on clean exit, rolls back on exception."""
    _ensure_engine()
    assert _SessionLocal is not None
    session = _SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
