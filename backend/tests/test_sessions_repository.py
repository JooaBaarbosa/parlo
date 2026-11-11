import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from parlo.auth.models import Visitor
from parlo.llm.base import Usage
from parlo.sessions import repository as repo
from parlo.sessions.models import LLMUsage, Message, SessionRow, WordProgress
from parlo.sessions.turn_lock import try_turn_lock
from parlo.vocab.models import Word


async def _words(db: AsyncSession, n: int = 3) -> list[int]:
    rows = [
        Word(
            word=f"word{i}",
            ipa="/x/",
            level="beginner",
            categories=["travel"],
            definition="d",
            examples=["e"],
            usage_notes="u",
            collocations=["c"],
        )
        for i in range(n)
    ]
    db.add_all(rows)
    await db.commit()
    return [w.id for w in rows]


async def _owner_session(db: AsyncSession, word_ids: list[int] | None = None) -> SessionRow:
    ids = word_ids if word_ids is not None else await _words(db)
    return await repo.create_session(
        db,
        owner_kind="owner",
        visitor_id=None,
        scenario_id="cafe",
        level="beginner",
        word_ids=ids,
    )


async def _visitor_session(db: AsyncSession) -> SessionRow:
    visitor = Visitor(ip="1.2.3.4")
    db.add(visitor)
    await db.commit()
    return await repo.create_session(
        db,
        owner_kind="visitor",
        visitor_id=visitor.id,
        scenario_id="cafe",
        level="beginner",
        word_ids=[],
    )


async def test_create_and_get_session_loads_words(db: AsyncSession) -> None:
    ids = await _words(db)
    session_id = (await _owner_session(db, ids)).id
    db.expire_all()
    loaded = await repo.get_session(db, session_id)
    assert loaded is not None
    assert loaded.status == "active"
    assert sorted(w.id for w in loaded.words) == sorted(ids)
    assert await repo.get_session(db, uuid.uuid4()) is None


async def test_existing_rows_default_to_conversation(db: AsyncSession) -> None:
    session_id = uuid.uuid4()
    await db.execute(
        text(
            "INSERT INTO sessions (id, owner_kind, scenario_id, level) "
            "VALUES (:id, 'owner', 'cafe', 'beginner')"
        ),
        {"id": session_id},
    )
    await db.commit()
    loaded = await repo.get_session(db, session_id)
    assert loaded is not None
    assert loaded.kind == "conversation"


async def test_add_message_assigns_sequential_positions(db: AsyncSession) -> None:
    session = await _owner_session(db)
    first = await repo.add_message(db, session.id, "tutor", "Hi!")
    second = await repo.add_message(db, session.id, "user", "Hello")
    third = await repo.add_message(db, session.id, "tutor", "Nice")
    assert [first.position, second.position, third.position] == [1, 2, 3]
    listed = await repo.list_messages(db, session.id)
    assert [m.content for m in listed] == ["Hi!", "Hello", "Nice"]
    last = await repo.last_message(db, session.id)
    assert last is not None and last.id == third.id


async def test_last_message_is_none_for_empty_session(db: AsyncSession) -> None:
    session = await _owner_session(db)
    assert await repo.last_message(db, session.id) is None


async def test_count_user_turns_ignores_tutor_messages(db: AsyncSession) -> None:
    session = await _owner_session(db)
    await repo.add_message(db, session.id, "tutor", "Hi")
    await repo.add_message(db, session.id, "user", "a")
    await repo.add_message(db, session.id, "tutor", "b")
    await repo.add_message(db, session.id, "user", "c")
    assert await repo.count_user_turns(db, session.id) == 2


async def test_save_analysis_upserts(db: AsyncSession) -> None:
    session = await _owner_session(db)
    message = await repo.add_message(db, session.id, "user", "hello")
    await repo.save_analysis(
        db, message_id=message.id, status="unavailable", corrections=[], word_usage=[]
    )
    correction = {"original": "a", "suggestion": "b", "kind": "grammar", "explanation": "x"}
    usage = [{"word_id": 1, "status": "used_correctly"}]
    await repo.save_analysis(
        db, message_id=message.id, status="ok", corrections=[correction], word_usage=usage
    )
    analyses = await repo.list_analyses(db, session.id)
    assert len(analyses) == 1
    assert analyses[0].status == "ok"
    assert analyses[0].corrections == [correction]
    assert analyses[0].word_usage == usage


async def test_finish_session_stores_feedback(db: AsyncSession) -> None:
    session = await _owner_session(db)
    session_id = session.id
    await repo.finish_session(db, session_id, {"points": ["x"]})
    db.expire_all()
    loaded = await repo.get_session(db, session_id)
    assert loaded is not None
    assert loaded.status == "finished"
    assert loaded.finished_at is not None
    assert loaded.report_feedback == {"points": ["x"]}


async def test_demo_spend_since_sums_only_visitor_usage_in_window(db: AsyncSession) -> None:
    visitor_session = await _visitor_session(db)
    owner_session = await _owner_session(db)
    usage = Usage(model="claude-haiku-5-5", input_tokens=10, output_tokens=5)
    since = datetime.now(UTC) - timedelta(hours=1)
    await repo.record_usage(
        db, session_id=visitor_session.id, owner_kind="visitor", usage=usage, cost=Decimal("0.10")
    )
    await repo.record_usage(
        db, session_id=visitor_session.id, owner_kind="visitor", usage=usage, cost=Decimal("0.25")
    )
    await repo.record_usage(
        db, session_id=owner_session.id, owner_kind="owner", usage=usage, cost=Decimal("5")
    )
    old = LLMUsage(
        session_id=visitor_session.id,
        owner_kind="visitor",
        model="m",
        input_tokens=1,
        output_tokens=1,
        estimated_cost=Decimal("9"),
        created_at=since - timedelta(days=1),
    )
    db.add(old)
    await db.commit()
    assert await repo.demo_spend_since(db, since) == Decimal("0.35")
    assert await repo.demo_spend_since(db, datetime.now(UTC) + timedelta(hours=1)) == Decimal(0)


async def test_record_usage_stores_all_token_counts(db: AsyncSession) -> None:
    session = await _owner_session(db)
    usage = Usage(
        model="m",
        input_tokens=1,
        output_tokens=2,
        cache_read_tokens=3,
        cache_write_tokens=4,
    )
    await repo.record_usage(
        db, session_id=session.id, owner_kind="owner", usage=usage, cost=Decimal("0.000123")
    )
    row = (await db.execute(select(LLMUsage))).scalar_one()
    assert (row.input_tokens, row.output_tokens, row.cache_read_tokens, row.cache_write_tokens) == (
        1,
        2,
        3,
        4,
    )
    assert row.estimated_cost == Decimal("0.000123")


async def test_apply_word_progress_increments_counts(db: AsyncSession) -> None:
    ids = await _words(db)
    await repo.apply_word_progress(db, {ids[0]: "used_correctly", ids[1]: "not_used"})
    await repo.apply_word_progress(db, {ids[0]: "used_correctly", ids[2]: "used_incorrectly"})
    rows = {r.word_id: r for r in (await db.execute(select(WordProgress))).scalars()}
    assert rows[ids[0]].correct_count == 2
    assert rows[ids[1]].unused_count == 1
    assert rows[ids[2]].incorrect_count == 1
    assert rows[ids[2]].correct_count == 0


async def test_apply_word_progress_empty_is_noop(db: AsyncSession) -> None:
    await repo.apply_word_progress(db, {})


async def test_get_mastered_word_ids_threshold_is_three(db: AsyncSession) -> None:
    ids = await _words(db)
    for _ in range(2):
        await repo.apply_word_progress(db, {ids[0]: "used_correctly"})
    assert await repo.get_mastered_word_ids(db) == set()
    await repo.apply_word_progress(db, {ids[0]: "used_correctly", ids[1]: "used_correctly"})
    assert await repo.get_mastered_word_ids(db) == {ids[0]}


async def test_list_owner_sessions_newest_first_excludes_visitors(db: AsyncSession) -> None:
    older = await _owner_session(db, [])
    newer = await _owner_session(db, [])
    await _visitor_session(db)
    older.created_at = datetime.now(UTC) - timedelta(days=1)
    await db.commit()
    listed = await repo.list_owner_sessions(db)
    assert [s.id for s in listed] == [newer.id, older.id]


async def test_deleting_visitor_cascades_to_sessions_and_messages(db: AsyncSession) -> None:
    session = await _visitor_session(db)
    message = await repo.add_message(db, session.id, "user", "hi")
    await repo.save_analysis(db, message_id=message.id, status="ok", corrections=[], word_usage=[])
    usage = Usage(model="m", input_tokens=1, output_tokens=1)
    await repo.record_usage(
        db, session_id=session.id, owner_kind="visitor", usage=usage, cost=Decimal("0.5")
    )
    session_id = session.id
    visitor = await db.get(Visitor, session.visitor_id)
    assert visitor is not None
    await db.delete(visitor)
    await db.commit()
    db.expire_all()

    assert (await db.execute(select(func.count()).select_from(SessionRow))).scalar_one() == 0
    assert (await db.execute(select(func.count()).select_from(Message))).scalar_one() == 0
    assert await repo.list_analyses(db, session_id) == []
    # spend history survives the purge, detached from the session
    row = (await db.execute(select(LLMUsage))).scalar_one()
    assert row.session_id is None
    assert await repo.demo_spend_since(db, datetime.now(UTC) - timedelta(hours=1)) == Decimal("0.5")


async def test_turn_lock_is_exclusive_per_session_until_released(engine: AsyncEngine) -> None:
    sid, other = uuid.uuid4(), uuid.uuid4()

    first = await try_turn_lock(engine, sid)
    assert first is not None
    assert await try_turn_lock(engine, sid) is None
    other_lock = await try_turn_lock(engine, other)
    assert other_lock is not None

    await first.release()
    await first.release()  # idempotent
    again = await try_turn_lock(engine, sid)
    assert again is not None
    await again.release()
    await other_lock.release()


async def _advisory_lock_count(engine: AsyncEngine) -> int:
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted")
        )
        return int(result.scalar_one())


async def test_turn_lock_not_leaked_when_commit_is_cancelled(engine: AsyncEngine) -> None:
    calls = 0
    real_commit = AsyncConnection.commit

    async def cancelled_commit(self: AsyncConnection) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise asyncio.CancelledError
        await real_commit(self)

    with patch.object(AsyncConnection, "commit", cancelled_commit):
        with pytest.raises(asyncio.CancelledError):
            await try_turn_lock(engine, uuid.uuid4())

    # The connection that took the lock must not go back to the pool still holding it.
    assert await _advisory_lock_count(engine) == 0
