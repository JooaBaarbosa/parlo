from collections.abc import Awaitable, Callable

from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession


async def test_health_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_cors_allows_configured_origin(client: AsyncClient) -> None:
    response = await client.get("/api/health", headers={"Origin": "http://localhost:5173"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-credentials"] == "true"


async def test_db_fixture_connects_after_migrations(db: AsyncSession) -> None:
    result = await db.execute(text("SELECT version_num FROM alembic_version"))

    assert result.all() == []


async def test_truncate_all_empties_tables_without_a_model(
    engine: AsyncEngine, truncate_all: Callable[[AsyncEngine], Awaitable[None]]
) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE leak_probe (id serial PRIMARY KEY, v text)"))
        await conn.execute(text("INSERT INTO leak_probe (v) VALUES ('x')"))
    try:
        await truncate_all(engine)
        async with engine.connect() as conn:
            count = (await conn.execute(text("SELECT count(*) FROM leak_probe"))).scalar_one()
            next_id = (
                await conn.execute(text("INSERT INTO leak_probe (v) VALUES ('y') RETURNING id"))
            ).scalar_one()
        assert count == 0
        assert next_id == 1
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DROP TABLE leak_probe"))
