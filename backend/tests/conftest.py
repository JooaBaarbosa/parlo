import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from testcontainers.community.postgres import PostgresContainer

from parlo.app import create_app
from parlo.config import ModelPrice, Settings
from parlo.db import make_engine, make_session_factory


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    url = os.environ.get("PARLO_TEST_DATABASE_URL")
    if url:
        yield url
        return
    with PostgresContainer("postgres:18.6-alpine", driver="asyncpg") as pg:
        yield pg.get_connection_url()


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url,
        anthropic_api_key="test-key",
        llm_provider="fake",
        model_prices={
            "claude-sonnet-5-5": ModelPrice(
                input=Decimal("3"),
                output=Decimal("15"),
                cache_read=Decimal("0.3"),
                cache_write=Decimal("3.75"),
            ),
            "claude-haiku-5-5": ModelPrice(
                input=Decimal("1"),
                output=Decimal("5"),
                cache_read=Decimal("0.1"),
                cache_write=Decimal("1.25"),
            ),
        },
        owner_username="owner",
        owner_password_hash="",
        secret_key="test-secret",
        trust_proxy=False,
        cors_origins=["http://localhost:5173"],
        cookie_secure=False,
        run_background_jobs=False,
    )


@pytest.fixture(scope="session")
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    os.environ["PARLO_DATABASE_URL"] = database_url
    # env.py calls asyncio.run, so migrations must run outside the event loop thread.
    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "head")
    eng = make_engine(database_url)
    # The local test database is shared with the e2e API (seeded words and books): start empty.
    await _truncate_all(eng)
    yield eng
    await eng.dispose()


async def _truncate_all(engine: AsyncEngine) -> None:
    """Empty every real table in the public schema, whether or not its model was imported."""
    async with engine.begin() as conn:
        result = await conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        )
        tables = [row[0] for row in result]
        if tables:
            names = ", ".join(f'"{name}"' for name in tables)
            await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def truncate_all() -> Callable[[AsyncEngine], Awaitable[None]]:
    return _truncate_all


@pytest.fixture
async def db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    factory = make_session_factory(engine)
    async with factory() as session:
        yield session
    await _truncate_all(engine)


@pytest.fixture
async def client(settings: Settings, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
