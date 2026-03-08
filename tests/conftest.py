"""
Pytest fixtures for integration tests.

SAFETY: test_db uses a DEDICATED test database (URL must contain "test").
The conftest patches auth middleware and audit middleware session makers
so ASGI-client tests use the test DB for everything, including bcrypt verification.

E2E tests (tests/e2e/) hit the live Docker API at localhost:8000 via HTTP.
"""
import asyncio
import os
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://hashmind:hashmind_dev@localhost:5432/hashmind_test",
)

assert "test" in TEST_DB_URL.lower(), (
    f"SAFETY: TEST_DATABASE_URL must contain 'test' to prevent "
    f"accidental destruction of production data: {TEST_DB_URL}"
)

os.environ["REDIS_HOST"] = os.environ.get("REDIS_HOST", "localhost")
os.environ["REDIS_PORT"] = os.environ.get("REDIS_PORT", "6379")
os.environ["ES_HOST"] = os.environ.get("ES_HOST", "localhost")
os.environ["ES_PORT"] = os.environ.get("ES_PORT", "9200")
os.environ["DEBUG"] = os.environ.get("DEBUG", "true")

from app.main import app
from app.models import Base
from app.database import get_db


_test_engine = None
_test_session_factory = None


@pytest_asyncio.fixture(scope="function")
async def test_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Create a test database session against a DEDICATED test database.
    Creates tables before test and drops after.
    Never touches the production database.
    """
    global _test_engine, _test_session_factory

    _test_engine = create_async_engine(
        TEST_DB_URL,
        poolclass=NullPool,
        echo=False,
    )

    import redis.asyncio as aioredis
    try:
        r = aioredis.from_url("redis://localhost:6379/0", decode_responses=True)
        await r.flushdb()
        await r.aclose()
    except Exception:
        pass

    async with _test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    _test_session_factory = async_sessionmaker(
        _test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with _test_session_factory() as session:
        yield session
        await session.rollback()

    from app.redis_client import close_redis
    try:
        await close_redis()
    except Exception:
        pass

    async with _test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture(scope="function")
async def client(test_db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """
    Create a test HTTP client with all DB sessions patched to the test DB.
    This includes the route's get_db AND the auth middleware's session maker,
    so bcrypt verification, audit logging, etc. all hit the test DB.
    """
    import app.middleware.auth as auth_mod
    import app.database as db_mod

    original_auth_maker = auth_mod.async_session_maker
    original_db_maker = db_mod.async_session_maker

    auth_mod.async_session_maker = _test_session_factory
    db_mod.async_session_maker = _test_session_factory

    async def override_get_db():
        try:
            yield test_db
            await test_db.commit()
        except Exception:
            await test_db.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()
    auth_mod.async_session_maker = original_auth_maker
    db_mod.async_session_maker = original_db_maker
