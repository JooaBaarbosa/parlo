# ruff: noqa: F811  (fixtures imported from sibling test modules)
import asyncio
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.config import Settings
from parlo.llm.base import LLMError
from parlo.llm.fake import FakeLLM
from parlo.reports.generator import ReportFeedback, finish_and_report
from parlo.reports.scoreboard import compute_scoreboard, group_corrections
from parlo.sessions import repository as repo
from parlo.sessions.models import Analysis, LLMUsage, SessionRow, WordProgress
from parlo.tutor.engine import TutorDeps, demo_responder
from test_api_sessions import (  # noqa: F401
    Env,
    env,
    llm,
    new_session,
    owner,
    parse_sse,
    words,
)
from test_tutor_engine import _deps, _session, make_deps  # noqa: F401

FEEDBACK = ReportFeedback(improvements=["Pratique A.", "Pratique B."], interview=None)


def _analysis(status: str = "ok", usage: list[tuple[int, str]] | None = None) -> Analysis:
    return Analysis(
        message_id=1,
        status=status,
        corrections=[],
        word_usage=[{"word_id": w, "status": s} for w, s in usage or []],
    )


def test_scoreboard_correct_wins_over_incorrect() -> None:
    analyses = [
        _analysis(usage=[(1, "used_incorrectly"), (2, "used_incorrectly"), (3, "not_used")]),
        _analysis(usage=[(1, "used_correctly"), (2, "not_used"), (3, "not_used")]),
    ]

    assert compute_scoreboard([1, 2, 3], [a.word_usage for a in analyses]) == {
        1: "used_correctly",
        2: "used_incorrectly",
        3: "not_used",
    }


def test_scoreboard_ignores_unavailable_analyses() -> None:
    analyses = [_analysis("unavailable", [(1, "used_correctly")]), _analysis(usage=[])]
    ok = [a.word_usage for a in analyses if a.status == "ok"]

    assert compute_scoreboard([1], ok) == {1: "not_used"}


def test_group_corrections_by_kind() -> None:
    def correction(kind: str, original: str) -> dict[str, str]:
        return {"original": original, "suggestion": "s", "kind": kind, "explanation": "e"}

    a = _analysis()
    a.corrections = [correction("grammar", "g1"), correction("vocab", "v1")]
    b = _analysis()
    b.corrections = [correction("grammar", "g2")]

    grouped = group_corrections([a.corrections, b.corrections])

    assert {k: [c.original for c in v] for k, v in grouped.items()} == {
        "grammar": ["g1", "g2"],
        "vocab": ["v1"],
    }


async def _with_analysis(db: AsyncSession, session: SessionRow, status: str = "ok") -> None:
    user = await repo.add_message(db, session.id, "user", "I need a ticket")
    await repo.add_message(db, session.id, "tutor", "Sure.")
    usage = [{"word_id": session.words[0].id, "status": "used_correctly"}] if status == "ok" else []
    await repo.save_analysis(
        db,
        message_id=user.id,
        status="ok" if status == "ok" else "unavailable",
        corrections=[],
        word_usage=usage,
    )


async def _counts(db: AsyncSession) -> list[int]:
    result = await db.execute(select(WordProgress.correct_count).order_by(WordProgress.word_id))
    return list(result.scalars())


async def test_finish_updates_word_progress_for_owner(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    await _with_analysis(db, session)
    deps = _deps(make_deps, engine, settings, FakeLLM(structured_responses=[FEEDBACK]))

    report = await finish_and_report(deps, session.id)

    assert [e.status for e in report.scoreboard] == ["used_correctly", "not_used"]
    assert report.scoreboard[0].example == "e"
    assert report.feedback == FEEDBACK
    assert await _counts(db) == [1, 0]
    row = await repo.get_session(db, session.id)
    assert row is not None and row.status == "finished"
    usage = (await db.execute(select(LLMUsage))).scalars().all()
    assert [(u.owner_kind, u.model) for u in usage] == [("owner", settings.owner_model)]


async def test_finish_does_not_track_progress_for_visitor(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    await _with_analysis(db, session)
    fake = FakeLLM(structured_responses=[FEEDBACK])
    deps = _deps(make_deps, engine, settings, fake)

    report = await finish_and_report(deps, session.id)

    assert report.scoreboard[0].status == "used_correctly"
    assert (await db.execute(select(func.count()).select_from(WordProgress))).scalar_one() == 0
    assert fake.calls[0]["model"] == settings.demo_model


async def test_visitor_feedback_skipped_when_demo_budget_exhausted(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, visitor=True)
    await _with_analysis(db, session)
    db.add(
        LLMUsage(
            owner_kind="visitor",
            model=settings.demo_model,
            input_tokens=1,
            output_tokens=1,
            estimated_cost=settings.demo_daily_budget_usd,
        )
    )
    await db.commit()
    fake = FakeLLM(structured_responses=[FEEDBACK])
    deps = _deps(make_deps, engine, settings, fake)

    report = await finish_and_report(deps, session.id)

    assert report.feedback is None
    assert report.scoreboard[0].status == "used_correctly"
    assert fake.calls == []
    row = await repo.get_session(db, session.id)
    assert row is not None and row.status == "finished"


async def test_finish_twice_is_idempotent(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    await _with_analysis(db, session)
    fake = FakeLLM(structured_responses=[FEEDBACK])
    deps = _deps(make_deps, engine, settings, fake)

    first = await finish_and_report(deps, session.id)
    second = await finish_and_report(deps, session.id)

    assert second == first
    assert len(fake.calls) == 1
    assert await _counts(db) == [1, 0]


async def test_concurrent_finish_applies_progress_once(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    await _with_analysis(db, session)
    fake = FakeLLM(structured_responses=[FEEDBACK])
    deps = _deps(make_deps, engine, settings, fake)

    reports = await asyncio.gather(*(finish_and_report(deps, session.id) for _ in range(4)))

    assert all(r == reports[0] for r in reports)
    assert len(fake.calls) == 1
    assert await _counts(db) == [1, 0]


async def test_report_survives_feedback_failure(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    await _with_analysis(db, session)
    fake = FakeLLM(structured_responses=[LLMError("boom")])
    deps = _deps(make_deps, engine, settings, fake)

    report = await finish_and_report(deps, session.id)
    again = await finish_and_report(deps, session.id)

    assert report.feedback is None
    assert report.scoreboard[0].status == "used_correctly"
    assert again == report
    assert len(fake.calls) == 1
    assert await _counts(db) == [1, 0]


async def test_interview_report_includes_assessment(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db, scenario_id="tech-interview")
    await _with_analysis(db, session)
    fake = FakeLLM(responder=demo_responder)
    deps = _deps(make_deps, engine, settings, fake)

    report = await finish_and_report(deps, session.id)

    assert report.feedback is not None
    assert report.feedback.interview is not None
    assert 2 <= len(report.feedback.improvements) <= 3
    sent = fake.calls[0]["messages"]
    assert len(sent) == 1 and sent[0].role == "user"
    assert "I need a ticket" in sent[0].content


async def test_practice_report_has_no_assessment(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    deps = _deps(make_deps, engine, settings, FakeLLM(responder=demo_responder))

    report = await finish_and_report(deps, session.id)

    assert report.feedback is not None and report.feedback.interview is None


async def test_report_counts_unavailable_turns(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session = await _session(db)
    await _with_analysis(db, session, status="unavailable")
    deps = _deps(make_deps, engine, settings, FakeLLM(structured_responses=[FEEDBACK]))

    report = await finish_and_report(deps, session.id)

    assert report.unavailable_turns == 1
    assert {e.status for e in report.scoreboard} == {"not_used"}


@pytest.mark.usefixtures("words")
async def test_turn_limit_finishes_session_and_report_available(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("parlo.tutor.engine.TurnLimits.OWNER_MAX_TURNS", 1)
    c = await owner(env)
    sid = await new_session(c)
    early = await c.get(f"/api/sessions/{sid}/report")

    turn = await c.post(f"/api/sessions/{sid}/turns", json={"text": "I is happy"})

    assert early.status_code == 404
    assert early.json() == {"detail": {"code": "report_not_ready"}}
    names = [n for n, _ in parse_sse(turn)]
    assert names[-1] == "session_finished"
    report = await c.get(f"/api/sessions/{sid}/report")
    assert report.status_code == 200
    body = report.json()
    assert body["session_id"] == sid
    assert body["scenario"] == "Viagem"
    assert len(body["scoreboard"]) == 6
    assert body["corrections_by_kind"]["grammar"][0]["suggestion"] == "I am"
    assert len(body["feedback"]["improvements"]) == 2
    again = await c.post(f"/api/sessions/{sid}/finish")
    assert again.json() == body
    other = await c.post(f"/api/sessions/{uuid.uuid4()}/finish")
    assert other.status_code == 404


@pytest.mark.usefixtures("words")
async def test_finish_endpoint_ends_active_session(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c)

    r = await c.post(f"/api/sessions/{sid}/finish")

    assert r.status_code == 200
    assert (await c.get(f"/api/sessions/{sid}")).json()["status"] == "finished"


async def test_progress_failure_keeps_session_active_and_retry_completes(
    db: AsyncSession,
    engine: AsyncEngine,
    settings: Settings,
    make_deps: list[TutorDeps],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = await _session(db)
    await _with_analysis(db, session)
    fake = FakeLLM(structured_responses=[FEEDBACK, FEEDBACK])
    deps = _deps(make_deps, engine, settings, fake)

    async def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("db down")

    with monkeypatch.context() as m:
        m.setattr("parlo.sessions.repository.apply_word_progress", boom)
        with pytest.raises(RuntimeError):
            await finish_and_report(deps, session.id)

    row = await repo.get_session(db, session.id)
    assert row is not None and row.status == "active"
    assert await _counts(db) == []

    report = await finish_and_report(deps, session.id)

    assert report.scoreboard[0].status == "used_correctly"
    assert await _counts(db) == [1, 0]
