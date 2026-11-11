import asyncio
import math
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.auth.models import Visitor
from parlo.config import Settings
from parlo.db import make_session_factory
from parlo.llm.base import ChatMessage, LLMError, LLMInvalidOutput, SystemPrompt, Usage
from parlo.llm.factory import make_llm
from parlo.llm.fake import FakeLLM
from parlo.llm.pricing import estimate_cost
from parlo.scenarios.loader import Scenario, WordRange, WritingTask
from parlo.sessions import repository as repo
from parlo.sessions.models import Analysis, LLMUsage, Message, SessionRow
from parlo.tutor.analysis import Correction, TurnAnalysis, WordUsage
from parlo.tutor.engine import (
    REPLY_MAX_TOKENS,
    AnalysisReady,
    SessionFinished,
    TurnEvent,
    TurnFailed,
    TutorDelta,
    TutorDeps,
    TutorDone,
    retry_reply,
    start_turn,
)
from parlo.tutor.spend import DEMO_MAX_LLM_CALLS_PER_SESSION
from parlo.vocab.models import Word

WORDS = {
    "beginner": WordRange(min=40, max=80),
    "intermediate": WordRange(min=80, max=150),
    "advanced": WordRange(min=120, max=200),
}

SCENARIOS = {
    "travel": Scenario(
        id="travel",
        title="Viagem",
        description="d",
        type="practice",
        categories=["Travel"],
        levels=["beginner", "intermediate", "advanced"],
        tutor_role="You are a hotel clerk.",
        writing_task=WritingTask(genre="message", instruction="i", words=WORDS),
    ),
    "tech-interview": Scenario(
        id="tech-interview",
        title="Entrevista",
        description="d",
        type="interview",
        categories=["Work"],
        levels=["beginner", "intermediate", "advanced"],
        tutor_role="You are an interviewer.",
        writing_task=WritingTask(genre="answer", instruction="i", words=WORDS),
    ),
}

ANALYSIS = TurnAnalysis(
    corrections=[
        Correction(original="I is", suggestion="I am", kind="grammar", explanation="Use am.")
    ],
    word_usage=[WordUsage(word="Ticket", status="used_correctly")],
)


@pytest.fixture
async def make_deps(
    db: AsyncSession, engine: AsyncEngine, settings: Settings
) -> AsyncIterator[list[TutorDeps]]:
    created: list[TutorDeps] = []
    yield created
    for deps in created:
        await deps.drain()


def _deps(
    created: list[TutorDeps], engine: AsyncEngine, settings: Settings, llm: FakeLLM
) -> TutorDeps:
    deps = TutorDeps(
        llm=llm,
        session_factory=make_session_factory(engine),
        settings=settings,
        scenarios=SCENARIOS,
    )
    created.append(deps)
    return deps


async def _session(
    db: AsyncSession, *, scenario_id: str = "travel", visitor: bool = False
) -> SessionRow:
    words = [
        Word(
            word=w,
            ipa="/x/",
            level="beginner",
            categories=["Travel"],
            definition="d",
            examples=["e"],
            usage_notes="u",
            collocations=["c"],
        )
        for w in ("ticket", "luggage")
    ]
    db.add_all(words)
    visitor_id = None
    if visitor:
        row = Visitor(ip="1.2.3.4")
        db.add(row)
        await db.flush()
        visitor_id = row.id
    await db.commit()
    created = await repo.create_session(
        db,
        owner_kind="visitor" if visitor else "owner",
        visitor_id=visitor_id,
        scenario_id=scenario_id,
        level="beginner",
        word_ids=[w.id for w in words],
    )
    loaded = await repo.get_session(db, created.id)
    assert loaded is not None
    return loaded


async def _collect(events: AsyncIterator[TurnEvent]) -> list[TurnEvent]:
    return [event async for event in events]


async def _messages(db: AsyncSession, session: SessionRow) -> list[Message]:
    return await repo.list_messages(db, session.id)


async def test_practice_turn_emits_deltas_done_and_analysis(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    llm = FakeLLM(replies=["Sure, here is your ticket."], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "I is need a ticket"))

    deltas = [e for e in events if isinstance(e, TutorDelta)]
    assert "".join(d.text for d in deltas) == "Sure, here is your ticket."
    done_index = next(i for i, e in enumerate(events) if isinstance(e, TutorDone))
    assert all(isinstance(e, TutorDelta) for e in events[:done_index])
    ready = [e for e in events if isinstance(e, AnalysisReady)]
    assert len(ready) == 1 and events.index(ready[0]) > done_index
    assert ready[0].status == "ok"
    assert ready[0].analysis is not None
    assert ready[0].analysis.corrections[0].suggestion == "I am"
    assert not any(isinstance(e, SessionFinished | TurnFailed) for e in events)

    messages = await _messages(db, session)
    assert [m.role for m in messages] == ["user", "tutor"]
    assert messages[0].content == "I is need a ticket"
    assert messages[1].content == "Sure, here is your ticket."
    done = events[done_index]
    assert isinstance(done, TutorDone) and done.message_id == messages[1].id
    assert ready[0].message_id == messages[0].id

    saved = (await db.execute(select(Analysis))).scalar_one()
    assert saved.message_id == messages[0].id
    assert saved.status == "ok"
    ticket = next(w for w in session.words if w.word == "ticket")
    luggage = next(w for w in session.words if w.word == "luggage")
    assert sorted(saved.word_usage, key=lambda u: u["word_id"]) == sorted(
        [
            {"word_id": ticket.id, "status": "used_correctly"},
            {"word_id": luggage.id, "status": "not_used"},
        ],
        key=lambda u: u["word_id"],
    )


async def test_interview_turn_hides_analysis_but_saves_it(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, scenario_id="tech-interview")
    llm = FakeLLM(replies=["Tell me about a project."], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "I worked on an API"))

    assert any(isinstance(e, TutorDone) for e in events)
    assert not any(isinstance(e, AnalysisReady) for e in events)
    saved = (await db.execute(select(Analysis))).scalar_one()
    assert saved.status == "ok"
    assert saved.corrections[0]["original"] == "I is"


async def test_reply_failure_keeps_user_message_and_emits_reply_failed(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    llm = FakeLLM(replies=[LLMError("boom")], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Hello there"))

    assert TurnFailed(code="reply_failed") in events
    assert not any(isinstance(e, TutorDone) for e in events)
    ready = [e for e in events if isinstance(e, AnalysisReady)]
    assert len(ready) == 1 and ready[0].status == "ok"
    messages = await _messages(db, session)
    assert [m.role for m in messages] == ["user"]
    assert messages[0].content == "Hello there"


async def test_stream_interrupted_discards_partial_reply(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    llm = FakeLLM(
        replies=["one two three four"],
        structured_responses=[ANALYSIS],
        fail_stream_after_chunks=2,
    )
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Hello there"))

    assert len([e for e in events if isinstance(e, TutorDelta)]) == 2
    assert TurnFailed(code="reply_failed") in events
    messages = await _messages(db, session)
    assert [m.role for m in messages] == ["user"]


async def test_client_disconnect_saves_nothing_partial_but_keeps_analysis(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    llm = FakeLLM(replies=["one two three four"], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    stream = start_turn(deps, session, "Hello there")
    first = await anext(stream)
    assert isinstance(first, TutorDelta)
    await stream.aclose()
    await deps.drain()

    messages = await _messages(db, session)
    assert [m.role for m in messages] == ["user"]
    saved = (await db.execute(select(Analysis))).scalar_one()
    assert saved.status == "ok"


async def test_invalid_analysis_retried_once_then_unavailable(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    llm = FakeLLM(
        replies=["Nice to meet you."],
        structured_responses=[LLMInvalidOutput("bad"), LLMInvalidOutput("bad again")],
    )
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Hello there"))

    assert any(isinstance(e, TutorDone) for e in events)
    ready = [e for e in events if isinstance(e, AnalysisReady)]
    assert len(ready) == 1
    assert ready[0].status == "unavailable" and ready[0].analysis is None
    await deps.drain()
    saved = (await db.execute(select(Analysis))).scalar_one()
    assert saved.status == "unavailable"
    structured_calls = [c for c in llm.calls if c["method"] == "structured"]
    assert len(structured_calls) == 3  # two inline attempts + one background retry


async def test_background_retry_overwrites_unavailable_with_ok(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    llm = FakeLLM(
        replies=["Nice to meet you."],
        structured_responses=[LLMInvalidOutput("bad"), LLMError("down"), ANALYSIS],
    )
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Hello there"))
    ready = next(e for e in events if isinstance(e, AnalysisReady))
    assert ready.status == "unavailable"

    await deps.drain()
    assert not deps.background_tasks
    db.expire_all()
    saved = (await db.execute(select(Analysis))).scalar_one()
    assert saved.status == "ok"
    assert saved.corrections[0]["suggestion"] == "I am"


async def test_usage_recorded_per_call_with_cost(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    llm = FakeLLM(replies=["Sure."], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    await _collect(start_turn(deps, session, "Hello there"))

    rows = list((await db.execute(select(LLMUsage))).scalars())
    assert len(rows) == 2
    for row in rows:
        assert row.session_id == session.id
        assert row.owner_kind == "owner"
        assert row.model == settings.owner_model
        usage = Usage(
            model=row.model,
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            cache_read_tokens=row.cache_read_tokens,
            cache_write_tokens=row.cache_write_tokens,
        )
        assert row.input_tokens > 0 and row.output_tokens > 0
        assert row.estimated_cost == estimate_cost(usage, settings.model_prices)
    assert all(c["model"] == settings.owner_model for c in llm.calls)


async def test_demo_turn_uses_demo_model(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    llm = FakeLLM(replies=["Sure."], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    await _collect(start_turn(deps, session, "Hello there"))

    assert {c["model"] for c in llm.calls} == {settings.demo_model}
    rows = list((await db.execute(select(LLMUsage))).scalars())
    assert {r.owner_kind for r in rows} == {"visitor"}


async def test_demo_turn_refused_when_budget_exhausted(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    await repo.add_message(db, session.id, "user", "Hi")
    db.add(
        LLMUsage(
            session_id=None,
            owner_kind="visitor",
            model=settings.demo_model,
            input_tokens=1,
            output_tokens=1,
            estimated_cost=settings.demo_daily_budget_usd,
            created_at=datetime.now(UTC),
        )
    )
    await db.commit()
    llm = FakeLLM(structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    with pytest.raises(HTTPException) as exc_info:
        await _collect(start_turn(deps, session, "Another one"))
    assert exc_info.value.status_code == 429
    assert exc_info.value.detail == {"code": "demo_budget_exhausted"}

    with pytest.raises(HTTPException):
        await _collect(retry_reply(deps, session))

    assert llm.calls == []
    messages = await _messages(db, session)
    assert [m.content for m in messages] == ["Hi"]


async def test_session_finished_emitted_at_demo_limit(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    for i in range(6):
        await repo.add_message(db, session.id, "user", f"Message {i}")
        await repo.add_message(db, session.id, "tutor", f"Reply {i}")
    llm = FakeLLM(structured_responses=[ANALYSIS, ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    seventh = await _collect(start_turn(deps, session, "Seventh"))
    assert not any(isinstance(e, SessionFinished) for e in seventh)

    eighth = await _collect(start_turn(deps, session, "Eighth"))
    assert isinstance(eighth[-1], SessionFinished)
    assert any(isinstance(e, TutorDone) for e in eighth)
    assert any(isinstance(e, AnalysisReady) for e in eighth)


async def test_retry_reply_regenerates_without_new_user_message(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    await repo.add_message(db, session.id, "user", "Hello there")
    llm = FakeLLM(replies=["Welcome back."])
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(retry_reply(deps, session))

    assert "".join(e.text for e in events if isinstance(e, TutorDelta)) == "Welcome back."
    assert any(isinstance(e, TutorDone) for e in events)
    assert not any(isinstance(e, AnalysisReady) for e in events)
    assert [c["method"] for c in llm.calls] == ["stream_text"]
    assert llm.calls[0]["messages"][-1].content == "Hello there"
    messages = await _messages(db, session)
    assert [m.role for m in messages] == ["user", "tutor"]
    assert messages[-1].content == "Welcome back."


async def test_history_sent_to_llm_is_capped_at_20_messages(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    for i in range(12):
        await repo.add_message(db, session.id, "user", f"User {i}")
        await repo.add_message(db, session.id, "tutor", f"Tutor {i}")
    assert len(await _messages(db, session)) == 24
    llm = FakeLLM(structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Newest"))

    assert any(isinstance(e, TutorDone) for e in events)
    assert len(llm.calls) == 2
    for call in llm.calls:
        sent = call["messages"]
        # Last 20 of 25 start on a tutor message, which is dropped so the window starts with user.
        assert len(sent) == 19 and len(sent) <= 20
        assert sent[0].role == "user" and sent[0].content == "User 3"
        assert sent[-1].role == "user" and sent[-1].content == "Newest"
        assert sent[-2].role == "assistant" and sent[-2].content == "Tutor 11"


async def test_cancelled_consumer_does_not_kill_pending_analysis(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    gate = asyncio.Event()

    class SlowAnalysisLLM(FakeLLM):
        async def structured[T: BaseModel](self, **kwargs: Any) -> tuple[T, Usage]:
            await gate.wait()
            return await super().structured(**kwargs)

    llm = SlowAnalysisLLM(replies=["Sure."], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)
    reply_done = asyncio.Event()

    async def consume() -> None:
        async for event in start_turn(deps, session, "Hello there"):
            if isinstance(event, TutorDone):
                reply_done.set()

    consumer = asyncio.create_task(consume())
    await reply_done.wait()
    consumer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await consumer

    gate.set()
    await deps.drain()
    saved = (await db.execute(select(Analysis))).scalar_one()
    assert saved.status == "ok"
    assert [m.role for m in await _messages(db, session)] == ["user", "tutor"]


async def test_fake_provider_uses_demo_responder(settings: Settings) -> None:
    llm = make_llm(settings)
    flagged, _ = await llm.structured(
        model="m",
        system=SystemPrompt(stable="s"),
        messages=[ChatMessage(role="user", content="Yes I is ready")],
        schema=TurnAnalysis,
        max_tokens=100,
    )
    assert flagged.corrections[0].kind == "grammar"
    assert (flagged.corrections[0].original, flagged.corrections[0].suggestion) == (
        "I is",
        "I am",
    )
    clean, _ = await llm.structured(
        model="m",
        system=SystemPrompt(stable="s"),
        messages=[ChatMessage(role="user", content="I am ready")],
        schema=TurnAnalysis,
        max_tokens=100,
    )
    assert clean.corrections == [] and clean.word_usage == []

    class Other(BaseModel):
        text: str

    with pytest.raises(LLMError):
        await llm.structured(
            model="m",
            system=SystemPrompt(stable="s"),
            messages=[ChatMessage(role="user", content="x")],
            schema=Other,
            max_tokens=100,
        )


def _reservation(settings: Settings, call: dict[str, Any], max_tokens: int) -> Decimal:
    system: SystemPrompt = call["system"]
    chars = len(system.stable) + len(system.volatile)
    chars += sum(len(m.content) for m in call["messages"])
    price = settings.model_prices[call["model"]]
    return (math.ceil(chars / 3) * price.input + max_tokens * price.output) / Decimal(1_000_000)


async def _demo_spend_today(db: AsyncSession) -> Decimal:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return await repo.demo_spend_since(db, start)


async def _usage_rows(db: AsyncSession) -> list[LLMUsage]:
    result = await db.execute(
        select(LLMUsage).order_by(LLMUsage.id).execution_options(populate_existing=True)
    )
    return list(result.scalars())


async def test_visitor_disconnect_during_retry_keeps_reservation(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    await repo.add_message(db, session.id, "user", "Hello there")
    llm = FakeLLM(replies=["one two three four"])
    deps = _deps(make_deps, engine, settings, llm)

    stream = retry_reply(deps, session)
    assert isinstance(await anext(stream), TutorDelta)
    await stream.aclose()

    expected = _reservation(settings, llm.calls[0], REPLY_MAX_TOKENS)
    rows = await _usage_rows(db)
    assert [(r.session_id, r.owner_kind, r.estimated_cost) for r in rows] == [
        (session.id, "visitor", expected)
    ]
    assert await _demo_spend_today(db) == expected


async def test_visitor_mid_stream_error_keeps_reservation(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    llm = FakeLLM(
        replies=["one two three four"],
        structured_responses=[ANALYSIS],
        fail_stream_after_chunks=2,
    )
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Hello there"))

    assert TurnFailed(code="reply_failed") in events
    reply_call = next(c for c in llm.calls if c["method"] == "stream_text")
    reserved = _reservation(settings, reply_call, REPLY_MAX_TOKENS)
    costs = [r.estimated_cost for r in await _usage_rows(db)]
    assert len(costs) == 2 and reserved in costs
    assert await _demo_spend_today(db) == sum(costs)


async def test_visitor_success_settles_reservations_to_actual_cost(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    llm = FakeLLM(replies=["Sure."], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    await _collect(start_turn(deps, session, "Hello there"))

    rows = await _usage_rows(db)
    assert len(rows) == 2
    for row in rows:
        usage = Usage(
            model=row.model, input_tokens=row.input_tokens, output_tokens=row.output_tokens
        )
        assert row.output_tokens < REPLY_MAX_TOKENS
        assert row.estimated_cost == estimate_cost(usage, settings.model_prices)


async def _fill_calls(db: AsyncSession, session: SessionRow, count: int) -> None:
    db.add_all(
        LLMUsage(
            session_id=session.id,
            owner_kind="visitor",
            model="claude-haiku-5-5",
            input_tokens=1,
            output_tokens=1,
            estimated_cost=Decimal(0),
        )
        for _ in range(count)
    )
    await db.commit()


async def test_visitor_call_cap_refuses_before_saving_message(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    await _fill_calls(db, session, DEMO_MAX_LLM_CALLS_PER_SESSION)
    llm = FakeLLM(structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    with pytest.raises(HTTPException) as exc_info:
        await _collect(start_turn(deps, session, "Hello there"))

    assert exc_info.value.status_code == 429
    assert exc_info.value.detail == {"code": "demo_session_limit"}
    assert llm.calls == []
    assert await _messages(db, session) == []


async def test_visitor_call_cap_reached_by_analysis_marks_it_unavailable(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    await _fill_calls(db, session, DEMO_MAX_LLM_CALLS_PER_SESSION - 1)
    llm = FakeLLM(replies=["Sure."], structured_responses=[ANALYSIS])
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Hello there"))
    await deps.drain()

    assert any(isinstance(e, TutorDone) for e in events)
    ready = next(e for e in events if isinstance(e, AnalysisReady))
    assert ready.status == "unavailable"
    assert [c["method"] for c in llm.calls] == ["stream_text"]
    assert len(await _usage_rows(db)) == DEMO_MAX_LLM_CALLS_PER_SESSION


async def test_visitor_background_retry_skipped_when_budget_exhausted(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    factory = make_session_factory(engine)

    class ExhaustingLLM(FakeLLM):
        structured_count = 0

        async def structured[T: BaseModel](self, **kwargs: Any) -> tuple[T, Usage]:
            self.structured_count += 1
            if self.structured_count == 2:
                async with factory() as other:
                    other.add(
                        LLMUsage(
                            owner_kind="visitor",
                            model="claude-haiku-5-5",
                            input_tokens=1,
                            output_tokens=1,
                            estimated_cost=settings.demo_daily_budget_usd,
                        )
                    )
                    await other.commit()
            raise LLMInvalidOutput("bad")

    llm = ExhaustingLLM(replies=["Sure."])
    deps = _deps(make_deps, engine, settings, llm)

    events = await _collect(start_turn(deps, session, "Hello there"))
    await deps.drain()

    assert next(e for e in events if isinstance(e, AnalysisReady)).status == "unavailable"
    assert llm.structured_count == 2
    db.expire_all()
    assert (await db.execute(select(Analysis))).scalar_one().status == "unavailable"


async def test_owner_invalid_output_usage_is_recorded(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    billed = Usage(model=settings.owner_model, input_tokens=100, output_tokens=50)
    llm = FakeLLM(
        replies=["Sure."],
        structured_responses=[LLMInvalidOutput("bad", usage=billed), ANALYSIS],
    )
    deps = _deps(make_deps, engine, settings, llm)

    await _collect(start_turn(deps, session, "Hello there"))

    rows = await _usage_rows(db)
    assert len(rows) == 3
    assert any(
        (r.input_tokens, r.output_tokens) == (100, 50)
        and r.estimated_cost == estimate_cost(billed, settings.model_prices)
        for r in rows
    )


async def test_spawned_task_failure_is_logged(
    engine: AsyncEngine,
    settings: Settings,
    make_deps: list[TutorDeps],
    caplog: pytest.LogCaptureFixture,
) -> None:
    deps = _deps(make_deps, engine, settings, FakeLLM())

    async def boom() -> None:
        raise RuntimeError("background boom")

    task = deps.spawn(boom())
    await deps.drain()

    assert task.done()
    assert any(
        r.levelname == "ERROR" and r.exc_info and "background boom" in str(r.exc_info[1])
        for r in caplog.records
    )
