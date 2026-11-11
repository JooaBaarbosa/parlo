import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.types import Message

from parlo.app import create_app
from parlo.auth.passwords import hash_password
from parlo.auth.tokens import COOKIE_NAME
from parlo.config import Settings
from parlo.llm.base import LLMError, StreamDone, TextDelta, Usage
from parlo.llm.fake import FakeLLM
from parlo.scenarios.loader import Scenario
from parlo.sessions import repository as repo
from parlo.sessions.models import LLMUsage
from parlo.sessions.turn_lock import try_turn_lock
from parlo.tutor.engine import demo_responder
from parlo.tutor.spend import DEMO_MAX_LLM_CALLS_PER_SESSION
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


def word_example(word: str) -> str:
    """First dataset example seeded by `words`: even-numbered words have one, odd ones none."""
    return f"I use {word} every day." if int(word[-1]) % 2 == 0 else ""


@pytest.fixture
async def words(db: AsyncSession) -> None:
    for level in ("beginner", "intermediate"):
        for i in range(8):
            example = word_example(f"{level}{i}")
            db.add(
                Word(
                    word=f"{level}{i}",
                    ipa=f"/{i}/",
                    level=level,
                    categories=["Travel", "Work"],
                    definition=f"definition {level} {i}",
                    examples=[example, "Another example."] if example else [],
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


async def new_session(
    c: AsyncClient, scenario: str = "travel", level: str = "beginner", kind: str | None = None
) -> str:
    body = {"scenario_id": scenario, "level": level}
    if kind is not None:
        body["kind"] = kind
    r = await c.post("/api/sessions", json=body)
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


@pytest.mark.usefixtures("words")
async def test_visitor_session_call_cap_returns_http_429(env: Env, db: AsyncSession) -> None:
    c = await visitor(env)
    sid = await new_session(c)
    db.add_all(
        LLMUsage(
            session_id=uuid.UUID(sid),
            owner_kind="visitor",
            model="claude-haiku-5-5",
            input_tokens=1,
            output_tokens=1,
            estimated_cost=Decimal(0),
        )
        for _ in range(DEMO_MAX_LLM_CALLS_PER_SESSION)
    )
    await db.commit()

    r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hi"})

    assert r.status_code == 429
    assert r.json() == {"detail": {"code": "demo_session_limit"}}
    assert (await c.get(f"/api/sessions/{sid}")).json()["messages"] == []
    assert env.llm.calls == []


@pytest.mark.usefixtures("words")
async def test_turn_at_limit_finishes_session_without_calling_tutor(
    env: Env, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("parlo.tutor.engine.TurnLimits.OWNER_MAX_TURNS", 1)
    c = await owner(env)
    sid = await new_session(c)
    await repo.add_message(db, uuid.UUID(sid), "user", "hello")
    await repo.add_message(db, uuid.UUID(sid), "tutor", "hi there")

    r = await c.post(f"/api/sessions/{sid}/turns", json={"text": "one more"})

    assert r.status_code == 409
    assert r.json() == {"detail": {"code": "session_finished"}}
    assert (await c.get(f"/api/sessions/{sid}")).json()["status"] == "finished"
    assert (await c.get(f"/api/sessions/{sid}/report")).status_code == 200
    assert [call["method"] for call in env.llm.calls] == ["structured"]  # report feedback only


@pytest.mark.usefixtures("words")
async def test_retry_rejected_on_finished_session(env: Env, db: AsyncSession) -> None:
    c = await owner(env)
    sid = await new_session(c)
    await repo.add_message(db, uuid.UUID(sid), "user", "hello")
    await repo.finish_session(db, uuid.UUID(sid), {})

    r = await c.post(f"/api/sessions/{sid}/turns/retry")

    assert r.status_code == 409
    assert r.json() == {"detail": {"code": "session_finished"}}
    assert env.llm.calls == []


class GatedLLM(FakeLLM):
    """Blocks every LLM call until `gate` is set; `started` fires when one begins."""

    def __init__(self) -> None:
        super().__init__(responder=demo_responder)
        self.started = asyncio.Event()
        self.gate = asyncio.Event()

    async def stream_text(self, **kwargs: Any) -> AsyncIterator[TextDelta | StreamDone]:
        self.started.set()
        await self.gate.wait()
        async for chunk in super().stream_text(**kwargs):
            yield chunk

    async def structured[T: BaseModel](self, **kwargs: Any) -> tuple[T, Usage]:
        self.started.set()
        await self.gate.wait()
        return await super().structured(**kwargs)


@pytest.mark.usefixtures("words")
async def test_concurrent_retries_only_one_proceeds(
    settings: Settings, engine: AsyncEngine, db: AsyncSession
) -> None:
    llm = GatedLLM()
    app = create_app(
        settings.model_copy(update={"owner_password_hash": hash_password(PASSWORD)}), llm
    )
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            login = await c.post(
                "/api/auth/login", json={"username": "owner", "password": PASSWORD}
            )
            assert login.status_code == 204
            sid = await new_session(c)
            await repo.add_message(db, uuid.UUID(sid), "user", "hello")

            first = asyncio.create_task(c.post(f"/api/sessions/{sid}/turns/retry"))
            await llm.started.wait()
            try:
                second = await asyncio.wait_for(c.post(f"/api/sessions/{sid}/turns/retry"), 5)
                turn = await asyncio.wait_for(
                    c.post(f"/api/sessions/{sid}/turns", json={"text": "again"}), 5
                )
            finally:
                llm.gate.set()
            done = await first

            assert second.status_code == 409
            assert second.json() == {"detail": {"code": "turn_in_progress"}}
            assert turn.status_code == 409
            assert done.status_code == 200
            assert [n for n, _ in parse_sse(done)][-1] == "tutor_done"
            assert [call["method"] for call in llm.calls] == ["stream_text"]
            # The lock is released once the stream ends.
            assert (
                await c.post(f"/api/sessions/{sid}/turns", json={"text": "next"})
            ).status_code == 200


class HangingLLM(FakeLLM):
    """Streams one chunk, then hangs until the request is cancelled."""

    def __init__(self) -> None:
        super().__init__(responder=demo_responder)
        self.first_chunk_sent = asyncio.Event()

    async def stream_text(self, **kwargs: Any) -> AsyncIterator[TextDelta | StreamDone]:
        yield TextDelta("Hi ")
        self.first_chunk_sent.set()
        await asyncio.Event().wait()
        yield TextDelta("never")


@pytest.mark.usefixtures("words")
async def test_turn_lock_released_when_client_disconnects_mid_stream(
    settings: Settings, engine: AsyncEngine
) -> None:
    llm = HangingLLM()
    app = create_app(
        settings.model_copy(update={"owner_password_hash": hash_password(PASSWORD)}), llm
    )
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            login = await c.post(
                "/api/auth/login", json={"username": "owner", "password": PASSWORD}
            )
            assert login.status_code == 204
            sid = await new_session(c)
            cookie = f"{COOKIE_NAME}={c.cookies[COOKIE_NAME]}"

        # Raw ASGI call so the client can disconnect while the reply is still streaming.
        body = json.dumps({"text": "hello"}).encode()
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": f"/api/sessions/{sid}/turns",
            "raw_path": f"/api/sessions/{sid}/turns".encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"host", b"test"),
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"cookie", cookie.encode()),
            ],
            "client": ("127.0.0.1", 1234),
            "server": ("test", 80),
        }
        request_sent = False
        statuses: list[int] = []

        async def receive() -> Message:
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            await llm.first_chunk_sent.wait()
            return {"type": "http.disconnect"}

        async def send(message: Message) -> None:
            if message["type"] == "http.response.start":
                statuses.append(message["status"])

        await asyncio.wait_for(app(scope, receive, send), 5)

        assert statuses == [200]
        lock = await try_turn_lock(engine, uuid.UUID(sid))
        assert lock is not None
        await lock.release()


class SpySession(AsyncSession):
    instances: list[SpySession] = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.closed = False
        SpySession.instances.append(self)

    async def close(self) -> None:
        self.closed = True
        await super().close()


@pytest.mark.usefixtures("words")
async def test_request_db_session_closed_before_tutor_streams(
    settings: Settings, engine: AsyncEngine
) -> None:
    open_during_stream: list[int] = []

    class ProbeLLM(FakeLLM):
        async def stream_text(self, **kwargs: Any) -> AsyncIterator[TextDelta | StreamDone]:
            open_during_stream.append(sum(1 for s in SpySession.instances if not s.closed))
            async for chunk in super().stream_text(**kwargs):
                yield chunk

    llm = ProbeLLM(responder=demo_responder)
    app = create_app(
        settings.model_copy(update={"owner_password_hash": hash_password(PASSWORD)}), llm
    )
    async with app.router.lifespan_context(app):
        # Only request-scoped sessions (get_db) come from the spy; the engine keeps its own.
        app.state.session_factory = async_sessionmaker(
            app.state.engine, class_=SpySession, expire_on_commit=False
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            login = await c.post(
                "/api/auth/login", json={"username": "owner", "password": PASSWORD}
            )
            assert login.status_code == 204
            sid = await new_session(c)
            SpySession.instances.clear()

            turn = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hello"})

    assert turn.status_code == 200
    assert SpySession.instances  # the turn request did use a request session
    assert open_during_stream == [0]


@pytest.mark.usefixtures("words")
async def test_turn_on_writing_session_409_wrong_session_kind(
    env: Env, engine: AsyncEngine
) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    # Holding the turn lock proves the kind is checked before the lock is taken.
    lock = await try_turn_lock(engine, uuid.UUID(sid))
    assert lock is not None
    try:
        turn = await c.post(f"/api/sessions/{sid}/turns", json={"text": "hi"})
        retry = await c.post(f"/api/sessions/{sid}/turns/retry")
    finally:
        await lock.release()

    assert turn.status_code == 409
    assert turn.json() == {"detail": {"code": "wrong_session_kind"}}
    assert retry.status_code == 409
    assert retry.json() == {"detail": {"code": "wrong_session_kind"}}
    assert env.llm.calls == []


@pytest.mark.usefixtures("words")
async def test_conversation_flow_still_works_with_kind_default(env: Env) -> None:
    c = await owner(env)

    created = await c.post("/api/sessions", json={"scenario_id": "travel", "level": "beginner"})
    sid = created.json()["id"]
    turn = await c.post(f"/api/sessions/{sid}/turns", json={"text": "I is happy"})
    detail = (await c.get(f"/api/sessions/{sid}")).json()
    listing = (await c.get("/api/sessions")).json()

    assert created.status_code == 201
    assert created.json()["kind"] == "conversation"
    assert [n for n, _ in parse_sse(turn)][-2:] == ["tutor_done", "analysis"]
    assert detail["kind"] == "conversation"
    assert detail["items"] == []
    assert detail["writing_task"] is None
    assert len(detail["messages"]) == 2
    assert [s["kind"] for s in listing] == ["conversation"]
