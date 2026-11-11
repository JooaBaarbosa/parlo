# ruff: noqa: F811  (fixtures imported from sibling test modules)
import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.config import Settings
from parlo.llm.fake import FakeLLM
from parlo.sessions import repository as repo
from parlo.sessions.models import SessionRow, WordProgress
from parlo.tutor.engine import TutorDeps
from parlo.vocab.models import Word
from parlo.writing import repository as writing_repo
from parlo.writing.report import WritingReport, finish_writing_and_report
from test_api_sessions import Env, env, llm, new_session, owner, visitor, words  # noqa: F401
from test_tutor_engine import _deps, make_deps  # noqa: F401

pytestmark = pytest.mark.usefixtures("words")


async def _writing_session(db: AsyncSession) -> tuple[SessionRow, list[int]]:
    ids = list((await db.execute(select(Word.id).order_by(Word.id).limit(6))).scalars())
    row = await repo.create_session(
        db,
        owner_kind="owner",
        visitor_id=None,
        scenario_id="travel",
        level="beginner",
        word_ids=ids,
        kind="writing",
    )
    session = await repo.get_session(db, row.id)
    assert session is not None
    return session, [w.id for w in session.words]


def _feedback(usage: list[tuple[int, str]], corrections: list[str] | None = None) -> dict[str, Any]:
    return {
        "verdict": "needs_work",
        "corrections": [
            {"original": o, "suggestion": "s", "kind": "grammar", "explanation": "e"}
            for o in corrections or []
        ],
        "word_usage": [{"word_id": w, "status": s} for w, s in usage],
        "improved_version": "better",
        "comment": "c",
    }


async def _attempt(
    db: AsyncSession,
    session: SessionRow,
    position: int,
    attempt: int,
    status: str,
    feedback: dict[str, Any] | None = None,
) -> None:
    item = await writing_repo.get_item(db, session.id, position)
    assert item is not None
    row = await writing_repo.insert_attempt(db, item.id, attempt, f"text {position}.{attempt}")
    assert row is not None
    if status != "pending":
        await writing_repo.complete_attempt(
            db,
            row.id,
            status="ok" if status == "ok" else "failed",
            feedback=feedback,
        )


async def _report(
    db: AsyncSession,
    engine: AsyncEngine,
    settings: Settings,
    make_deps: list[TutorDeps],
    session: SessionRow,
) -> WritingReport:
    deps = _deps(make_deps, engine, settings, FakeLLM())
    return await finish_writing_and_report(deps, session.id)


async def _counts(db: AsyncSession) -> dict[int, tuple[int, int, int]]:
    result = await db.execute(
        select(
            WordProgress.word_id,
            WordProgress.correct_count,
            WordProgress.incorrect_count,
            WordProgress.unused_count,
        )
    )
    return {w: (c, i, u) for w, c, i, u in result.all()}


async def test_scoreboard_uses_only_first_attempts(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session, ids = await _writing_session(db)
    await _attempt(db, session, 0, 1, "ok", _feedback([(ids[0], "used_incorrectly")]))
    await _attempt(db, session, 0, 2, "ok", _feedback([(ids[0], "used_correctly")]))

    report = await _report(db, engine, settings, make_deps, session)

    status = {e.word_id: e.status for e in report.scoreboard}
    assert status[ids[0]] == "used_incorrectly"
    assert report.kind == "writing"


async def test_skipped_and_failed_items_count_not_used(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session, ids = await _writing_session(db)
    await _attempt(db, session, 1, 1, "failed")
    await _attempt(db, session, 2, 1, "pending")

    report = await _report(db, engine, settings, make_deps, session)

    assert [e.status for e in report.scoreboard] == ["not_used"] * 6
    assert await _counts(db) == {w: (0, 0, 1) for w in ids}


async def test_task_usage_counts_toward_scoreboard(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session, ids = await _writing_session(db)
    await _attempt(db, session, 0, 1, "ok", _feedback([(ids[0], "used_incorrectly")]))
    await _attempt(db, session, 6, 1, "ok", _feedback([(ids[0], "used_correctly")]))

    report = await _report(db, engine, settings, make_deps, session)

    assert {e.word_id: e.status for e in report.scoreboard}[ids[0]] == "used_correctly"
    assert [a.attempt for a in report.task.attempts] == [1]
    assert report.task.attempts[0].text == "text 6.1"
    assert report.task.instruction == "i"


async def test_items_without_feedback_counted(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session, ids = await _writing_session(db)
    await _attempt(db, session, 0, 1, "ok", _feedback([(ids[0], "used_correctly")], ["x", "y"]))
    await _attempt(db, session, 1, 1, "failed")
    await _attempt(db, session, 2, 1, "pending")
    await _attempt(db, session, 3, 1, "failed")
    await _attempt(db, session, 3, 2, "ok", _feedback([(ids[3], "used_correctly")], ["z"]))

    report = await _report(db, engine, settings, make_deps, session)

    # Items 1, 2, 4, 5 and the task have no ok attempt; item 3 has an ok second attempt.
    assert report.items_without_feedback == 5
    assert [c.original for c in report.corrections_by_kind["grammar"]] == ["x", "y", "z"]


async def test_finish_twice_applies_progress_once(
    db: AsyncSession, engine: AsyncEngine, settings: Settings, make_deps: list[TutorDeps]
) -> None:
    session, ids = await _writing_session(db)
    await _attempt(db, session, 0, 1, "ok", _feedback([(ids[0], "used_correctly")]))

    first = await _report(db, engine, settings, make_deps, session)
    second = await _report(db, engine, settings, make_deps, session)

    assert second == first
    counts = await _counts(db)
    assert counts[ids[0]] == (1, 0, 0)
    assert all(counts[w] == (0, 0, 1) for w in ids[1:])
    row = await repo.get_session(db, session.id)
    assert row is not None and row.status == "finished"


async def test_visitor_finish_does_not_touch_word_progress(env: Env, db: AsyncSession) -> None:
    c = await visitor(env)
    sid = await new_session(c, kind="writing")

    finished = await c.post(f"/api/sessions/{sid}/finish")

    assert finished.status_code == 200
    assert finished.json()["kind"] == "writing"
    assert (await db.execute(select(func.count()).select_from(WordProgress))).scalar_one() == 0
    row = await repo.get_session(db, uuid.UUID(sid))
    assert row is not None and row.status == "finished"


async def test_report_route_returns_writing_variant(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    not_ready = await c.get(f"/api/sessions/{sid}/report")
    await c.post(f"/api/sessions/{sid}/items/6/attempts", json={"text": "Dear friend, hello."})

    finished = await c.post(f"/api/sessions/{sid}/finish")
    report = await c.get(f"/api/sessions/{sid}/report")

    assert not_ready.status_code == 404
    assert not_ready.json()["detail"]["code"] == "report_not_ready"
    assert finished.status_code == 200
    body = report.json()
    assert report.status_code == 200
    assert body == finished.json()
    assert body["kind"] == "writing"
    assert set(body) == {
        "kind",
        "session_id",
        "scenario",
        "scoreboard",
        "corrections_by_kind",
        "task",
        "items_without_feedback",
    }
    assert len(body["scoreboard"]) == 6
    assert body["task"]["instruction"] == env.scenarios["travel"].writing_task.instruction  # type: ignore[union-attr]
    assert [a["attempt"] for a in body["task"]["attempts"]] == [1]
    assert body["items_without_feedback"] == 6
