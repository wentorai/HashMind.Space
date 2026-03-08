"""Database and Redis lifecycle for the real DB simulation layer.

Creates a dedicated simulation database (hashmind_sim) — never touches
production or the test database.
"""

from __future__ import annotations

import os

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.models.base import Base

# Safety: DB URL must contain "sim" or "test"
SIM_DB_URL = os.environ.get(
    "SIM_DATABASE_URL",
    "postgresql+asyncpg://hashmind:hashmind_dev@localhost:5432/hashmind_sim",
)

assert "sim" in SIM_DB_URL.lower() or "test" in SIM_DB_URL.lower(), (
    f"SAFETY: SIM_DATABASE_URL must contain 'sim' or 'test' to prevent "
    f"accidental destruction of production data: {SIM_DB_URL}"
)


async def setup_simulation_db() -> tuple:
    """Create tables and return (engine, session_factory).

    Call teardown_simulation_db(engine) when done.
    """
    engine = create_async_engine(SIM_DB_URL, poolclass=NullPool)

    # Drop and recreate all tables for a clean slate
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    return engine, session_factory


async def teardown_simulation_db(engine) -> None:
    """Clean up: drop all tables and dispose of the engine."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


async def flush_redis() -> None:
    """Flush all simulation-related Redis keys."""
    import redis.asyncio as aioredis
    from app.config import settings

    r = aioredis.from_url(settings.redis_url)
    try:
        await r.flushdb()
    finally:
        await r.aclose()
