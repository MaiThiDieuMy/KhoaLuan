from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


try:  # SQLAlchemy 2 is the locked runtime; this fallback lets repository checks run on legacy developer envs.
    from sqlalchemy.orm import DeclarativeBase

    class Base(DeclarativeBase):
        pass
except ImportError:  # pragma: no cover - only SQLAlchemy 1.4 compatibility
    from sqlalchemy.ext.declarative import declarative_base

    Base = declarative_base()


def _engine_url() -> str:
    return get_settings().database_url


def _engine_options(url: str) -> dict[str, object]:
    settings = get_settings()
    options: dict[str, object] = {"pool_pre_ping": True, "future": True}
    # SQLite's test pools do not accept QueuePool sizing parameters. The
    # production PostgreSQL engine is explicit so replicas cannot silently
    # multiply the driver's defaults until the database is exhausted.
    if not url.startswith("sqlite"):
        options.update(
            pool_size=settings.database_pool_size,
            max_overflow=settings.database_max_overflow,
            pool_timeout=settings.database_pool_timeout_seconds,
            pool_recycle=settings.database_pool_recycle_seconds,
        )
    return options


_url = _engine_url()
engine = create_engine(_url, **_engine_options(_url))
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
