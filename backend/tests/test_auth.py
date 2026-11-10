import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.app import create_app, validate_settings
from parlo.auth.demo import ensure_demo_budget
from parlo.auth.login_limit import LOGIN_FAILURE_WINDOW, MAX_LOGIN_FAILURES
from parlo.auth.models import LoginFailure, Visitor
from parlo.auth.passwords import hash_password, verify_password
from parlo.auth.tokens import COOKIE_NAME, load_token, make_owner_token, make_visitor_token
from parlo.cli import main
from parlo.config import ModelPrice, Settings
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
    header = response.headers["set-cookie"]
    assert f'{COOKIE_NAME}=""' in header
    assert "Max-Age=0" in header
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


async def test_secure_flag_set_when_cookie_secure(
    owner_settings: Settings, engine: AsyncEngine, db: AsyncSession
) -> None:
    app = create_app(
        owner_settings.model_copy(update={"cookie_secure": True, "secret_key": "x" * 32})
    )
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            login = await c.post(
                "/api/auth/login", json={"username": "owner", "password": PASSWORD}
            )
            demo = await c.post("/api/demo/start")
            logout = await c.post("/api/auth/logout")

    for response in (login, demo, logout):
        assert "secure" in response.headers["set-cookie"].lower()


async def test_secure_flag_absent_by_default(owner_client: AsyncClient) -> None:
    response = await owner_client.post(
        "/api/auth/login", json={"username": "owner", "password": PASSWORD}
    )

    assert "secure" not in response.headers["set-cookie"].lower()


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("not-an-ip", "127.0.0.1"),
        ("<script>" * 100, "127.0.0.1"),
        ("2001:0DB8:0:0:0:0:0:1", "2001:db8::1"),
        ("203.0.113.7, 10.0.0.1", "203.0.113.7"),
    ],
)
async def test_forwarded_for_is_parsed_and_normalized(
    settings: Settings, engine: AsyncEngine, db: AsyncSession, header: str, expected: str
) -> None:
    app = create_app(settings.model_copy(update={"trust_proxy": True}))
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            await c.post("/api/demo/start", headers={"X-Forwarded-For": header})

    ips = [v.ip for v in (await db.execute(Visitor.__table__.select())).all()]
    assert ips == [expected]


async def test_concurrent_demo_starts_respect_ip_limit(
    client: AsyncClient, db: AsyncSession
) -> None:
    results = await asyncio.gather(*(client.post("/api/demo/start") for _ in range(8)))

    assert sorted(r.status_code for r in results) == [201] * 3 + [429] * 5


async def test_login_rate_limited_after_repeated_failures(
    owner_client: AsyncClient, db: AsyncSession
) -> None:
    for _ in range(MAX_LOGIN_FAILURES):
        wrong = await owner_client.post(
            "/api/auth/login", json={"username": "owner", "password": "nope"}
        )
        assert wrong.status_code == 401

    # Locked out even with the right password until the window passes.
    response = await owner_client.post(
        "/api/auth/login", json={"username": "owner", "password": PASSWORD}
    )

    assert response.status_code == 429
    assert response.json() == {"detail": {"code": "login_rate_limited"}}
    assert "set-cookie" not in response.headers


async def test_login_failures_outside_window_do_not_count(
    owner_client: AsyncClient, db: AsyncSession
) -> None:
    old = datetime.now(UTC) - LOGIN_FAILURE_WINDOW - timedelta(minutes=1)
    db.add_all(LoginFailure(ip="127.0.0.1", created_at=old) for _ in range(MAX_LOGIN_FAILURES))
    await db.commit()

    await _login(owner_client)


async def test_successful_login_is_not_counted_as_failure(
    owner_client: AsyncClient, db: AsyncSession
) -> None:
    await _login(owner_client)

    assert (await db.execute(select(func.count()).select_from(LoginFailure))).scalar_one() == 0


def test_validate_settings_requires_cost_config_for_anthropic(settings: Settings) -> None:
    real = settings.model_copy(update={"secret_key": "x" * 32, "llm_provider": "anthropic"})
    zero = ModelPrice(
        input=Decimal(0), output=Decimal(5), cache_read=Decimal(0), cache_write=Decimal(0)
    )
    owner_price = settings.model_prices[settings.owner_model]
    broken: list[dict[str, object]] = [
        {"anthropic_api_key": ""},
        {"model_prices": {settings.owner_model: owner_price}},
        {"model_prices": {settings.demo_model: settings.model_prices[settings.demo_model]}},
        {"model_prices": {**settings.model_prices, settings.demo_model: zero}},
        {
            "model_prices": {
                **settings.model_prices,
                settings.owner_model: owner_price.model_copy(update={"output": Decimal(0)}),
            }
        },
    ]
    for update in broken:
        with pytest.raises(ValueError):
            validate_settings(real.model_copy(update=update))
    validate_settings(real)


def test_validate_settings_fake_provider_needs_prices_but_allows_zero(settings: Settings) -> None:
    zero = ModelPrice(
        input=Decimal(0), output=Decimal(0), cache_read=Decimal(0), cache_write=Decimal(0)
    )
    validate_settings(
        settings.model_copy(
            update={
                "anthropic_api_key": "",
                "model_prices": {settings.owner_model: zero, settings.demo_model: zero},
            }
        )
    )
    with pytest.raises(ValueError):
        validate_settings(settings.model_copy(update={"model_prices": {}}))


def test_validate_settings_rejects_weak_secret_in_production_like_configs(
    settings: Settings,
) -> None:
    for weak in ("change-me", "short"):
        with pytest.raises(ValueError):
            validate_settings(
                settings.model_copy(update={"secret_key": weak, "cookie_secure": True})
            )
        with pytest.raises(ValueError):
            validate_settings(
                settings.model_copy(update={"secret_key": weak, "llm_provider": "anthropic"})
            )
    validate_settings(settings)
    validate_settings(
        settings.model_copy(
            update={"secret_key": "x" * 32, "cookie_secure": True, "llm_provider": "anthropic"}
        )
    )


def test_env_example_boots_with_fake_provider() -> None:
    example = Settings(_env_file=".env.example")

    assert example.llm_provider == "fake"
    assert example.secret_key == ""
    validate_settings(example)
