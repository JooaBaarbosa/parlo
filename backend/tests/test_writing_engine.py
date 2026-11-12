import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.auth.models import Visitor
from parlo.config import Settings
from parlo.db import make_session_factory
from parlo.llm.base import LLMError, LLMInvalidOutput, Usage
from parlo.llm.fake import FakeLLM
from parlo.scenarios.loader import Scenario, WordRange, WritingTask
from parlo.sessions import repository as sessions_repo
from parlo.sessions.models import LLMUsage, SessionRow
from parlo.tutor.analysis import Correction, WordUsage
from parlo.tutor.engine import TutorDeps, demo_responder
from parlo.vocab.models import Word
from parlo.writing import engine as writing_engine
from parlo.writing import repository as repo
from parlo.writing.engine import WritingFeedback, evaluate_attempt
from parlo.writing.models import WritingAttempt, WritingItem

SCENARIOS = {
    "travel": Scenario(
        id="travel",
        title="Viagem",
        description="d",
        type="practice",
        categories=["Travel"],
        levels=["beginner", "intermediate", "advanced"],
        tutor_role="You are a hotel clerk.",
        writing_task=WritingTask(
            genre="message",
            instruction="Write a message booking a room for two nights.",
            words={
                "beginner": WordRange(min=40, max=80),
                "intermediate": WordRange(min=80, max=150),
                "advanced": WordRange(min=120, max=200),
            },
        ),
    )
}
NAMES = ["ticket", "luggage", "hotel", "airport", "passport", "map"]


def _feedback(*usage: tuple[str, str], comment: str = "Bom trabalho.") -> WritingFeedback:
    return WritingFeedback(
        verdict="needs_work",
        corrections=[
            Correction(original="I is", suggestion="I am", kind="grammar", explanation="Use am.")
        ],
        word_usage=[WordUsage(word=w, status=s) for w, s in usage],  # type: ignore[arg-type]
        improved_version="I am at the airport.",
        comment=comment,
    )


@pytest.fixture
async def made_deps(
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


async def _session(db: AsyncSession, *, visitor: bool = False) -> SessionRow:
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
        for w in NAMES
    ]
    db.add_all(words)
    visitor_id = None
    if visitor:
        row = Visitor(ip="1.2.3.4")
        db.add(row)
        await db.flush()
        visitor_id = row.id
    await db.commit()
    created = await sessions_repo.create_session(
        db,
        owner_kind="visitor" if visitor else "owner",
        visitor_id=visitor_id,
        scenario_id="travel",
        level="beginner",
        word_ids=[w.id for w in words],
        kind="writing",
    )
    loaded = await sessions_repo.get_session(db, created.id)
    assert loaded is not None
    return loaded


async def _attempt(
    db: AsyncSession, session: SessionRow, position: int, text: str, number: int = 1
) -> tuple[WritingItem, WritingAttempt]:
    item = await repo.get_item(db, session.id, position)
    assert item is not None
    attempt = await repo.insert_attempt(db, item.id, number, text)
    assert attempt is not None
    return item, attempt


def _word_id(session: SessionRow, name: str) -> int:
    return next(w.id for w in session.words if w.word == name)


async def test_sentence_feedback_saved_ok_with_only_item_word(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 0, "I is at the ticket office.")
    llm = FakeLLM(
        structured_responses=[
            _feedback(("ticket", "used_correctly"), ("luggage", "used_correctly"))
        ]
    )
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.status == "ok"
    assert updated.feedback is not None
    assert updated.feedback["verdict"] == "needs_work"
    assert updated.feedback["corrections"][0]["suggestion"] == "I am"
    assert updated.feedback["improved_version"] == "I am at the airport."
    assert updated.feedback["comment"] == "Bom trabalho."
    assert updated.feedback["word_usage"] == [
        {"word_id": _word_id(session, "ticket"), "status": "used_correctly"}
    ]
    assert llm.calls[0]["messages"][0].content.startswith("Target words: ticket\n")


async def test_task_feedback_evaluates_all_six_words(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 6, "A long text.")
    llm = FakeLLM(
        structured_responses=[_feedback(("ticket", "used_correctly"), ("map", "used_incorrectly"))]
    )
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.feedback is not None
    usage = {u["word_id"]: u["status"] for u in updated.feedback["word_usage"]}
    assert len(usage) == 6
    assert usage[_word_id(session, "ticket")] == "used_correctly"
    assert usage[_word_id(session, "map")] == "used_incorrectly"
    assert usage[_word_id(session, "hotel")] == "not_used"
    first = llm.calls[0]["messages"][0].content.split("\n", 1)[0]
    assert first == "Target words: " + ", ".join(NAMES)


async def test_unknown_words_in_feedback_dropped_and_missing_become_not_used(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 1, "My luggage is heavy.")
    llm = FakeLLM(
        structured_responses=[_feedback(("Ticket", "used_correctly"), ("zebra", "used_correctly"))]
    )
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.feedback is not None
    assert updated.feedback["word_usage"] == [
        {"word_id": _word_id(session, "luggage"), "status": "not_used"}
    ]


async def test_invalid_output_retried_once_then_ok(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 0, "I have a ticket.")
    llm = FakeLLM(
        structured_responses=[LLMInvalidOutput("bad"), _feedback(("ticket", "used_correctly"))]
    )
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.status == "ok"
    assert len(llm.calls) == 2


async def test_invalid_output_twice_marks_failed(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 0, "I have a ticket.")
    llm = FakeLLM(structured_responses=[LLMInvalidOutput("bad"), LLMInvalidOutput("worse")])
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.status == "failed"
    assert updated.feedback is None
    assert len(llm.calls) == 2


async def test_llm_error_marks_failed(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 0, "I have a ticket.")
    llm = FakeLLM(structured_responses=[LLMError("down")])
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.status == "failed"
    assert len(llm.calls) == 1


async def test_demo_budget_refusal_marks_failed_and_raises_429(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    item, attempt = await _attempt(db, session, 0, "I have a ticket.")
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
    llm = FakeLLM(structured_responses=[_feedback(("ticket", "used_correctly"))])
    deps = _deps(made_deps, engine, settings, llm)

    with pytest.raises(HTTPException) as exc_info:
        await evaluate_attempt(deps, session, item, attempt, None)

    assert exc_info.value.status_code == 429
    assert llm.calls == []
    db.expire_all()
    saved = (await db.execute(select(WritingAttempt))).scalar_one()
    assert saved.status == "failed"


async def test_second_attempt_prompt_includes_previous_text_and_feedback(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, first = await _attempt(db, session, 0, "I is at the ticket office.")
    llm = FakeLLM(
        structured_responses=[
            _feedback(("ticket", "used_correctly"), comment="Primeiro comentario."),
            _feedback(("ticket", "used_correctly")),
        ]
    )
    deps = _deps(made_deps, engine, settings, llm)
    first_done = await evaluate_attempt(deps, session, item, first, None)
    second = await repo.insert_attempt(db, item.id, 2, "I am at the ticket office.")
    assert second is not None

    await evaluate_attempt(deps, session, item, second, first_done)

    first_content = llm.calls[0]["messages"][0].content
    content = llm.calls[1]["messages"][0].content
    assert "Previous attempt" not in first_content
    assert "what improved" not in first_content
    assert content.startswith(
        "Target words: ticket\nPrevious attempt:\nI is at the ticket office.\n"
    )
    assert content.endswith("\nText:\nI am at the ticket office.")
    assert "Primeiro comentario." in content
    assert '"suggestion": "I am"' in content
    assert '"word": "ticket"' in content  # word_id mapped back to the word
    assert "what improved" in content
    assert "what improved" not in llm.calls[1]["system"].stable


async def test_task_prompt_includes_instruction_and_level_range(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 6, "A long text.")
    sentence_item = await repo.get_item(db, session.id, 0)
    assert sentence_item is not None
    llm = FakeLLM(structured_responses=[_feedback(), _feedback()])
    deps = _deps(made_deps, engine, settings, llm)

    await evaluate_attempt(deps, session, item, attempt, None)
    _, sentence = await _attempt(db, session, 0, "I have a ticket.")
    await evaluate_attempt(deps, session, sentence_item, sentence, None)

    task_system = llm.calls[0]["system"]
    assert "Write a message booking a room for two nights." in task_system.stable
    assert "40 to 80 words" in task_system.stable
    assert task_system.volatile == ""
    assert "followed the task instruction" in task_system.stable
    assert "tone" in task_system.stable
    assert "followed the task instruction" not in llm.calls[1]["system"].stable
    assert "Write a message booking" not in llm.calls[1]["system"].stable


async def test_usage_recorded_in_llm_usage(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    item, attempt = await _attempt(db, session, 0, "I have a ticket.")
    llm = FakeLLM(structured_responses=[_feedback(("ticket", "used_correctly"))])
    deps = _deps(made_deps, engine, settings, llm)

    await evaluate_attempt(deps, session, item, attempt, None)

    rows = list((await db.execute(select(LLMUsage))).scalars())
    assert len(rows) == 1
    assert rows[0].session_id == session.id
    assert rows[0].owner_kind == "owner"
    assert rows[0].model == settings.owner_model
    assert rows[0].input_tokens > 0 and rows[0].output_tokens > 0


async def test_demo_responder_returns_valid_writing_feedback() -> None:
    from parlo.llm.base import ChatMessage

    content = "Target words: Ticket, luggage\nText:\nI is at the ticket office."
    result = demo_responder(WritingFeedback, [ChatMessage(role="user", content=content)])

    assert isinstance(result, WritingFeedback)
    assert result.verdict == "needs_work"
    assert result.corrections[0].suggestion == "I am"
    assert result.improved_version == "I am at the ticket office."
    assert [(u.word, u.status) for u in result.word_usage] == [
        ("Ticket", "used_correctly"),
        ("luggage", "not_used"),
    ]
    assert result.comment == "Correção automática da demonstração."

    clean = demo_responder(
        WritingFeedback,
        [ChatMessage(role="user", content="Target words: ticket\nText:\nI am here.")],
    )
    assert isinstance(clean, WritingFeedback) and clean.verdict == "correct"


async def test_visitor_attempt_uses_demo_model(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, made_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    item, attempt = await _attempt(db, session, 0, "I have a ticket.")
    llm = FakeLLM(structured_responses=[_feedback(("ticket", "used_correctly"))])
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.status == "ok"
    assert llm.calls[-1]["model"] == settings.demo_model
    rows = list((await db.execute(select(LLMUsage))).scalars())
    assert [(u.owner_kind, u.model) for u in rows] == [("visitor", settings.demo_model)]


class _SlowLLM(FakeLLM):
    async def structured[T: BaseModel](self, **kwargs: Any) -> tuple[T, Usage]:
        await asyncio.sleep(5)
        return await super().structured(**kwargs)


async def test_evaluation_timeout_marks_failed(
    db: AsyncSession,
    engine: AsyncEngine,
    settings: Settings,
    made_deps: list[TutorDeps],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(writing_engine, "EVALUATION_TIMEOUT_SECONDS", 0.05)
    session = await _session(db)
    item, attempt = await _attempt(db, session, 0, "I have a ticket.")
    llm = _SlowLLM(structured_responses=[_feedback(("ticket", "used_correctly"))])
    deps = _deps(made_deps, engine, settings, llm)

    updated = await evaluate_attempt(deps, session, item, attempt, None)

    assert updated.status == "failed"
    assert updated.feedback is None


def test_evaluation_timeout_is_100_seconds() -> None:
    assert writing_engine.EVALUATION_TIMEOUT_SECONDS == 100
