"""Async engine, session factory and FastAPI session dependency.

Why: one engine per process keeps the pool bounded, and a single dependency
keeps transaction boundaries in the routers instead of inside services.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import Settings, get_settings


class Base(DeclarativeBase):
    """Declarative base; alembic compares its metadata against the database."""


def build_engine(settings: Settings) -> AsyncEngine:
    """Build an engine for the given settings so tests can point at another database."""
    return create_async_engine(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
    )


_settings: Settings = get_settings()
engine: AsyncEngine = build_engine(_settings)
async_session_maker: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    expire_on_commit=False,
    autoflush=False,
)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield a session per request, committing on success and rolling back on error.

    Why commit here: services never commit, so without this an accepted write would
    be silently discarded when the request ends.
    """
    async with async_session_maker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        else:
            await session.commit()


async def init_db() -> None:
    """Create tables from metadata.

    Alembic owns the schema (see migrations); this exists only as a fallback for
    disposable scratch databases. It needs the pg_trgm extension for the
    restaurant name index, hence the explicit CREATE EXTENSION.
    """
    from sqlalchemy import text

    from app.core import models  # noqa: F401  (import registers the tables on Base.metadata)

    async with engine.begin() as connection:
        await connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await connection.run_sync(Base.metadata.create_all)
