import json
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack
from decimal import Decimal
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.app import create_app
from parlo.auth.passwords import hash_password
from parlo.config import Settings
from parlo.llm.base import LLMError
from parlo.llm.fake import FakeLLM
from parlo.scenarios.loader import Scenario
from parlo.sessions import repository as repo
from parlo.sessions.models import LLMUsage
from parlo.tutor.engine import demo_responder
from parlo.vocab.models import Word

PASSWORD = "correct horse battery staple"


class Env:
    def __init__(
        self,
        llm: FakeLLM,
        new_client: Callable[[], AsyncClient],
        scenarios: dict[str, Scenario],
    ) -> None:
        self.llm = llm
        self.new_client = new_client
        self.scenarios = scenarios


@pytest.fixture
async def llm() -> FakeLLM:
    return FakeLLM(responder=demo_responder)


@pytest.fixture
async def env(settings: Settings, engine: AsyncEngine, llm: FakeLLM) -> AsyncIterator[Env]:
    owner_settings = settings.model_copy(update={"owner_password_hash": hash_password(PASSWORD)})
    app = create_app(owner_settings, llm)
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(app.router.lifespan_context(app))
        clients: list[AsyncClient] = []

        def new_client() -> AsyncClient:
            c = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
            clients.append(c)
            return c

        yield Env(llm, new_client, app.state.scenarios)
        for c in clients:
            await c.aclose()


@pytest.fixture
async def words(db: AsyncSession) -> None:
    for level in ("beginner", "intermediate"):
        for i in range(8):
            db.add(
                Word(
                    word=f"{level}{i}",
                    ipa=f"/{i}/",
                    level=level,
                    categories=["Travel", "Work"],
                    definition=f"definition {level} {i}",
                    examples=[],
                    usage_notes="",
                    collocations=[],
                )
            )
    await db.commit()


async def owner(env: Env) -> AsyncClient:
    c = env.new_client()
    r = await c.post("/api/auth/login", json={"username": "owner", "password": PASSWORD})
    assert r.status_code == 204
    return c


async def visitor(env: Env) -> AsyncClient:
    c = env.new_client()
    r = await c.post("/api/demo/start")
    assert r.status_code == 201
    return c


async def new_session(c: AsyncClient, scenario: str = "travel", level: str = "beginner") -> str:
    r = await c.post("/api/sessions", json={"scenario_id": scenario, "level": level})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def parse_sse(response: Response) -> list[tuple[str, dict[str, object]]]:
    events = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n")
        assert name.startswith("event: ")
        assert data.startswith("data: ")
        events.append((name[7:], json.loads(data[6:])))
    return events


@pytest.mark.usefixtures("words")
async def test_create_session_returns_six_target_words(env: Env) -> None:
    c = await owner(env)

    r = await c.post("/api/sessions", json={"scenario_id": "travel", "level": "beginner"})

    assert r.status_code == 201
    body = r.json()
    assert body["scenario"] == {"id": "travel", "title": "Viagem", "type": "practice"}
    assert body["level"] == "beginner"
    assert body["status"] == "active"
    assert body["turn_limit"] == 30
    assert len(body["target_words"]) == 6
    assert set(body["target_words"][0]) == {"id", "word", "ipa", "definition"}
    assert (await c.get(f"/api/sessions/{body['id']}")).status_code == 200
    listing = (await c.get("/api/sessions")).json()
    assert [s["scenario_title"] for s in listing] == ["Viagem"]


@pytest.mark.usefixtures("words")
async def test_create_session_rejects_level_not_in_scenario(env: Env) -> None:
    c = await owner(env)
    only_beginner = env.scenarios["travel"].model_copy(update={"levels": ["beginner"]})
    with patch.dict(env.scenarios, {"travel": only_beginner}):
        rejected = await c.post(
            "/api/sessions", json={"scenario_id": "travel", "level": "advanced"}
        )
        unknown = await c.post("/api/sessions", json={"scenario_id": "nope", "level": "beginner"})

    assert rejected.status_code == 422
    assert unknown.status_code == 422


@pytest.mark.usefixtures("words")
async def test_visitor_second_session_conflict(env: Env) -> None:
    c = await visitor(env)
    first = await c.post("/api/sessions", json={"scenario_id": "travel", "level": "beginner"})

    second = await c.post("/api/sessions", json={"scenario_id": "travel", "level": "beginner"})

    assert first.status_code == 201
    assert first.json()["turn_limit"] == 8
    assert second.status_code == 409
    assert second.json() == {"detail": {"code": "demo_session_used"}}


async def test_visitor_cannot_list_sessions(env: Env) -> None:
    c = await visitor(env)

    assert (await c.get("/api/sessions")).status_code == 401


@pytest.mark.usefixtures("words")
async def test_turn_streams_events_in_order(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c)

    r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "  I is happy  "})

    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["x-accel-buffering"] == "no"
    events = parse_sse(r)
    names = [n for n, _ in events]
    assert set(names[:-2]) == {"tutor_delta"}
    assert names[-2:] == ["tutor_done", "analysis"]
    reply = "".join(str(d["text"]) for n, d in events if n == "tutor_delta")
    assert reply == "That sounds great. Tell me more."
    analysis = dict(events)["analysis"]
    assert analysis["status"] == "ok"
    assert analysis["corrections"][0]["suggestion"] == "I am"  # type: ignore[index]
    detail = (await c.get(f"/api/sessions/{sid}")).json()
    assert [(m["role"], m["content"]) for m in detail["messages"]] == [
        ("user", "I is happy"),
        ("tutor", "That sounds great. Tell me more."),
    ]
    assert [a["message_id"] for a in detail["analyses"]] == [detail["messages"][0]["id"]]


@pytest.mark.usefixtures("words")
async def test_turn_rejects_blank_and_too_long_text(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c)

    blank = await c.post(f"/api/sessions/{sid}/turns", json={"text": "   "})
    long = await c.post(f"/api/sessions/{sid}/turns", json={"text": "a" * 2001})

    assert blank.status_code == 422
    assert long.status_code == 422
    assert env.llm.calls == []
    at_limit = await c.post(f"/api/sessions/{sid}/turns", json={"text": "a" * 2000})
    assert at_limit.status_code == 200


@pytest.mark.usefixtures("words")
async def test_turn_in_progress_conflict(env: Env, db: AsyncSession) -> None:
    c = await owner(env)
    sid = await new_session(c)
    await repo.add_message(db, uuid.UUID(sid), "user", "hello")

    r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "again"})

    assert r.status_code == 409
    assert r.json() == {"detail": {"code": "turn_in_progress"}}
    assert env.llm.calls == []


@pytest.mark.usefixtures("words")
async def test_concurrent_insert_integrity_error_maps_to_409(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c)

    boom = IntegrityError("insert", {}, Exception("duplicate position"))
    with patch("parlo.sessions.repository.add_message", side_effect=boom):
        r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hi"})

    assert r.status_code == 409
    assert r.json() == {"detail": {"code": "turn_in_progress"}}


@pytest.mark.usefixtures("words")
async def test_finished_session_conflict(env: Env, db: AsyncSession) -> None:
    c = await owner(env)
    sid = await new_session(c)
    await repo.finish_session(db, uuid.UUID(sid), {})

    r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hi"})

    assert r.status_code == 409
    assert r.json() == {"detail": {"code": "session_finished"}}


@pytest.mark.usefixtures("words")
async def test_retry_after_reply_failed(env: Env) -> None:
    env.llm._replies = [LLMError("boom"), "Second try works."]
    c = await owner(env)
    sid = await new_session(c)

    failed = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hello"})
    blocked = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hello again"})
    retried = await c.post(f"/api/sessions/{sid}/turns/retry")

    assert parse_sse(failed)[0] == ("error", {"code": "reply_failed"})
    assert blocked.status_code == 409
    names = [n for n, _ in parse_sse(retried)]
    assert names[-1] == "tutor_done"
    assert "error" not in names
    nothing = await c.post(f"/api/sessions/{sid}/turns/retry")
    assert nothing.status_code == 409
    assert nothing.json() == {"detail": {"code": "nothing_to_retry"}}


@pytest.mark.usefixtures("words")
async def test_demo_budget_exhausted_returns_http_429(env: Env, db: AsyncSession) -> None:
    c = await visitor(env)
    sid = await new_session(c)
    db.add(
        LLMUsage(
            owner_kind="visitor",
            model="claude-haiku-5-5",
            input_tokens=1,
            output_tokens=1,
            estimated_cost=Decimal("1000"),
        )
    )
    await db.commit()

    r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hi"})

    assert r.status_code == 429
    assert r.json() == {"detail": {"code": "demo_budget_exhausted"}}
    assert (await c.get(f"/api/sessions/{sid}")).json()["messages"] == []


async def _probe(c: AsyncClient, sid: str) -> list[int]:
    return [
        (await c.get(f"/api/sessions/{sid}")).status_code,
        (await c.post(f"/api/sessions/{sid}/turns", json={"text": "hi"})).status_code,
        (await c.post(f"/api/sessions/{sid}/turns/retry")).status_code,
    ]


@pytest.mark.usefixtures("words")
async def test_cross_actor_access_returns_404(env: Env) -> None:
    owner_c = await owner(env)
    a = await visitor(env)
    b = await visitor(env)
    owner_sid = await new_session(owner_c)
    a_sid = await new_session(a)

    assert await _probe(a, owner_sid) == [404, 404, 404]
    assert await _probe(b, a_sid) == [404, 404, 404]
    assert await _probe(owner_c, a_sid) == [404, 404, 404]
    assert await _probe(owner_c, str(uuid.uuid4())) == [404, 404, 404]
    assert env.llm.calls == []
    assert await _probe(a, a_sid) == [200, 200, 409]


@pytest.mark.usefixtures("words")
async def test_interview_session_hides_analyses_while_active(env: Env, db: AsyncSession) -> None:
    c = await owner(env)
    sid = await new_session(c, scenario="tech-interview")
    r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "I is a developer"})
    assert "analysis" not in [n for n, _ in parse_sse(r)]

    active = (await c.get(f"/api/sessions/{sid}")).json()
    await repo.finish_session(db, uuid.UUID(sid), {})
    finished = (await c.get(f"/api/sessions/{sid}")).json()

    assert active["analyses"] == []
    assert len(active["messages"]) == 2
    assert len(finished["analyses"]) == 1


async def test_unauthenticated_401(env: Env) -> None:
    c = env.new_client()
    sid = str(uuid.uuid4())

    responses = [
        await c.post("/api/sessions", json={"scenario_id": "travel", "level": "beginner"}),
        await c.get("/api/sessions"),
        await c.get(f"/api/sessions/{sid}"),
        await c.post(f"/api/sessions/{sid}/turns", json={"text": "hi"}),
        await c.post(f"/api/sessions/{sid}/turns/retry"),
    ]

    assert [r.status_code for r in responses] == [401] * 5
