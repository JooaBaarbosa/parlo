import time
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.app import create_app
from parlo.auth.demo import ensure_demo_budget
from parlo.auth.models import Visitor
from parlo.auth.passwords import hash_password, verify_password
from parlo.auth.tokens import COOKIE_NAME, load_token, make_owner_token, make_visitor_token
from parlo.cli import main
from parlo.config import Settings
from parlo.sessions.models import LLMUsage

PASSWORD = "correct horse battery staple"


@pytest.fixture
def owner_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"owner_password_hash": hash_password(PASSWORD)})


@pytest.fixture
async def owner_client(owner_settings: Settings, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    app = create_app(owner_settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c


async def _login(c: AsyncClient) -> None:
    response = await c.post("/api/auth/login", json={"username": "owner", "password": PASSWORD})
    assert response.status_code == 204


async def test_login_sets_cookie_and_me_returns_owner(owner_client: AsyncClient) -> None:
    response = await owner_client.post(
        "/api/auth/login", json={"username": "owner", "password": PASSWORD}
    )

    assert response.status_code == 204
    header = response.headers["set-cookie"].lower()
    assert f"{COOKIE_NAME}=" in header
    assert "httponly" in header
    assert "samesite=lax" in header
    assert f"max-age={30 * 24 * 3600}" in header
    me = await owner_client.get("/api/auth/me")
    assert me.json() == {"kind": "owner"}


async def test_login_wrong_password_401(owner_client: AsyncClient) -> None:
    wrong_password = await owner_client.post(
        "/api/auth/login", json={"username": "owner", "password": "nope"}
    )
    wrong_user = await owner_client.post(
        "/api/auth/login", json={"username": "someone", "password": PASSWORD}
    )

    assert wrong_password.status_code == 401
    assert wrong_user.status_code == 401
    assert wrong_password.json() == wrong_user.json()
    assert "set-cookie" not in wrong_password.headers


async def test_login_without_configured_hash_401(client: AsyncClient) -> None:
    response = await client.post("/api/auth/login", json={"username": "owner", "password": ""})

    assert response.status_code == 401


async def test_logout_clears_cookie(owner_client: AsyncClient) -> None:
    await _login(owner_client)

    response = await owner_client.post("/api/auth/logout")

    assert response.status_code == 204
    assert f'{COOKIE_NAME}=""' in response.headers["set-cookie"]
    assert (await owner_client.get("/api/auth/me")).status_code == 401


async def test_me_without_cookie_401(client: AsyncClient) -> None:
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_tampered_cookie_401(owner_client: AsyncClient) -> None:
    await _login(owner_client)
    token = owner_client.cookies[COOKIE_NAME]
    owner_client.cookies.set(COOKIE_NAME, token[:-2] + ("aa" if token[-2:] != "aa" else "bb"))

    assert (await owner_client.get("/api/auth/me")).status_code == 401


async def test_cookie_signed_with_other_secret_401(
    owner_client: AsyncClient,
) -> None:
    owner_client.cookies.set(COOKIE_NAME, make_owner_token("another-secret"))

    assert (await owner_client.get("/api/auth/me")).status_code == 401


def test_owner_token_expires_after_30_days_and_visitor_after_24h() -> None:
    owner = make_owner_token("s")
    visitor = make_visitor_token("s", uuid.uuid4())
    now = time.time()

    def at(delta: float) -> SimpleNamespace:
        return SimpleNamespace(time=lambda: now + delta)

    with patch("itsdangerous.timed.time", at(29 * 86400)):
        assert load_token("s", owner) is not None
    with patch("itsdangerous.timed.time", at(31 * 86400)):
        assert load_token("s", owner) is None
    with patch("itsdangerous.timed.time", at(23 * 3600)):
        assert load_token("s", visitor) is not None
    with patch("itsdangerous.timed.time", at(25 * 3600)):
        assert load_token("s", visitor) is None


async def test_demo_start_creates_visitor(client: AsyncClient, db: AsyncSession) -> None:
    response = await client.post("/api/demo/start")

    assert response.status_code == 201
    assert response.json() == {"kind": "visitor"}
    assert f"max-age={24 * 3600}" in response.headers["set-cookie"].lower()
    visitors = (await db.execute(Visitor.__table__.select())).all()
    assert len(visitors) == 1
    assert (await client.get("/api/auth/me")).json() == {"kind": "visitor"}


async def test_visitor_cookie_401_after_visitor_purged(
    client: AsyncClient, db: AsyncSession
) -> None:
    await client.post("/api/demo/start")
    await db.execute(delete(Visitor))
    await db.commit()

    assert (await client.get("/api/auth/me")).status_code == 401


async def test_fourth_demo_start_same_ip_is_rate_limited(
    client: AsyncClient, db: AsyncSession
) -> None:
    for _ in range(3):
        assert (await client.post("/api/demo/start")).status_code == 201

    response = await client.post("/api/demo/start")

    assert response.status_code == 429
    assert response.json() == {"detail": {"code": "demo_rate_limited"}}


async def test_demo_start_refused_when_budget_exhausted(
    client: AsyncClient, db: AsyncSession, settings: Settings
) -> None:
    db.add(
        LLMUsage(
            owner_kind="visitor",
            model="claude-haiku-5-5",
            input_tokens=1,
            output_tokens=1,
            estimated_cost=settings.demo_daily_budget_usd,
        )
    )
    await db.commit()

    response = await client.post("/api/demo/start")

    assert response.status_code == 429
    assert response.json() == {"detail": {"code": "demo_budget_exhausted"}}


async def test_ensure_demo_budget_ignores_owner_spend(db: AsyncSession, settings: Settings) -> None:
    db.add(
        LLMUsage(
            owner_kind="owner",
            model="claude-sonnet-5-5",
            input_tokens=1,
            output_tokens=1,
            estimated_cost=Decimal("999"),
        )
    )
    await db.commit()

    await ensure_demo_budget(db, settings)


@pytest.mark.parametrize(("trust_proxy", "expected_status"), [(False, 429), (True, 201)])
async def test_forwarded_for_used_only_when_trust_proxy(
    settings: Settings,
    engine: AsyncEngine,
    db: AsyncSession,
    trust_proxy: bool,
    expected_status: int,
) -> None:
    app = create_app(settings.model_copy(update={"trust_proxy": trust_proxy}))
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            for i in range(3):
                r = await c.post("/api/demo/start", headers={"X-Forwarded-For": f"1.2.3.{i}"})
                assert r.status_code == 201
            response = await c.post("/api/demo/start", headers={"X-Forwarded-For": "1.2.3.9"})

    assert response.status_code == expected_status
    if trust_proxy:
        ips = {v.ip for v in (await db.execute(Visitor.__table__.select())).all()}
        assert ips == {"1.2.3.0", "1.2.3.1", "1.2.3.2", "1.2.3.9"}


def test_password_roundtrip() -> None:
    hashed = hash_password("abc")

    assert hashed.startswith("$argon2")
    assert verify_password("abc", hashed)
    assert not verify_password("abd", hashed)
    assert not verify_password("abc", "not-a-hash")


def test_cli_hash_password_prints_verifiable_hash(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "s3cret")

    main(["hash-password"])

    assert verify_password("s3cret", capsys.readouterr().out.strip())
