from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.sessions import repository as sessions_repo
from parlo.sessions.models import SessionRow
from parlo.vocab.models import Word
from parlo.writing import repository as repo
from parlo.writing.models import PENDING_STALE_AFTER, WritingAttempt, WritingItem


async def _word_ids(db: AsyncSession, n: int) -> list[int]:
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


async def _writing_session(db: AsyncSession) -> tuple[SessionRow, list[int]]:
    ids = await _word_ids(db, 6)
    session = await sessions_repo.create_session(
        db,
        owner_kind="owner",
        visitor_id=None,
        scenario_id="cafe",
        level="beginner",
        word_ids=ids,
        kind="writing",
    )
    return session, ids


async def _first_item(db: AsyncSession) -> WritingItem:
    session, _ = await _writing_session(db)
    item = await repo.get_item(db, session.id, 0)
    assert item is not None
    return item


async def test_create_writing_session_creates_seven_items(db: AsyncSession) -> None:
    session, ids = await _writing_session(db)
    items = await repo.list_items(db, session.id)
    assert [i.position for i in items] == list(range(7))
    assert [i.word_id for i in items[:6]] == ids
    assert all(i.kind == "sentence" for i in items[:6])
    assert items[6].kind == "task"
    assert items[6].word_id is None
    assert session.kind == "writing"


async def test_create_writing_session_requires_six_words(db: AsyncSession) -> None:
    ids = await _word_ids(db, 3)
    with pytest.raises(ValueError):
        await sessions_repo.create_session(
            db,
            owner_kind="owner",
            visitor_id=None,
            scenario_id="cafe",
            level="beginner",
            word_ids=ids,
            kind="writing",
        )


async def test_conversation_session_has_no_items_and_kind_conversation(db: AsyncSession) -> None:
    ids = await _word_ids(db, 3)
    session = await sessions_repo.create_session(
        db,
        owner_kind="owner",
        visitor_id=None,
        scenario_id="cafe",
        level="beginner",
        word_ids=ids,
    )
    assert session.kind == "conversation"
    assert await repo.list_items(db, session.id) == []


async def test_get_item_returns_none_when_missing(db: AsyncSession) -> None:
    session, _ = await _writing_session(db)
    assert await repo.get_item(db, session.id, 7) is None


async def test_insert_attempt_twice_returns_none(db: AsyncSession) -> None:
    item = await _first_item(db)
    first = await repo.insert_attempt(db, item.id, 1, "I like tea.")
    assert first is not None
    assert (first.status, first.text, first.feedback) == ("pending", "I like tea.", None)
    assert await repo.insert_attempt(db, item.id, 1, "other") is None
    assert await repo.insert_attempt(db, item.id, 2, "second") is not None


async def test_list_items_loads_attempts_in_order(db: AsyncSession) -> None:
    item = await _first_item(db)
    session_id = item.session_id
    await repo.insert_attempt(db, item.id, 2, "b")
    await repo.insert_attempt(db, item.id, 1, "a")
    db.expire_all()
    items = await repo.list_items(db, session_id)
    assert [a.attempt for a in items[0].attempts] == [1, 2]
    assert items[1].attempts == []


async def test_complete_attempt_stores_status_and_feedback(db: AsyncSession) -> None:
    item = await _first_item(db)
    attempt = await repo.insert_attempt(db, item.id, 1, "a")
    assert attempt is not None
    attempt_id = attempt.id
    await repo.complete_attempt(db, attempt_id, status="ok", feedback={"comment": "good"})
    db.expire_all()
    loaded = await db.get(WritingAttempt, attempt_id)
    assert loaded is not None
    assert loaded.status == "ok"
    assert loaded.feedback == {"comment": "good"}
    assert loaded.updated_at >= loaded.created_at


async def test_attempt_number_outside_1_2_rejected(db: AsyncSession) -> None:
    item = await _first_item(db)
    with pytest.raises(IntegrityError):
        await repo.insert_attempt(db, item.id, 3, "x")


async def _attempt_with(db: AsyncSession, item_id: int, status: str, age: timedelta) -> int:
    attempt = await repo.insert_attempt(db, item_id, 1, "x")
    assert attempt is not None
    await db.execute(
        text("UPDATE writing_attempts SET status = :s, updated_at = :t WHERE id = :id"),
        {"s": status, "t": datetime.now(UTC) - age, "id": attempt.id},
    )
    await db.commit()
    return attempt.id


async def test_claim_retry_only_failed_or_stale_pending(db: AsyncSession) -> None:
    session, _ = await _writing_session(db)
    ids = []
    for position, (status, age) in enumerate(
        [
            ("ok", timedelta(minutes=10)),
            ("pending", timedelta(minutes=1)),
            ("pending", timedelta(minutes=3)),
            ("failed", timedelta(seconds=1)),
        ]
    ):
        item = await repo.get_item(db, session.id, position)
        assert item is not None
        ids.append(await _attempt_with(db, item.id, status, age))
    now = datetime.now(UTC)
    assert [await repo.claim_retry(db, i, now) for i in ids] == [False, False, True, True]
    db.expire_all()
    claimed = await db.get(WritingAttempt, ids[3])
    assert claimed is not None
    assert claimed.status == "pending"
    # a second claim right away loses: the attempt is fresh pending now
    assert await repo.claim_retry(db, ids[3], now) is False


def test_effective_status_marks_stale_pending_failed() -> None:
    now = datetime.now(UTC)

    def make(status: str, age: timedelta) -> WritingAttempt:
        return WritingAttempt(item_id=1, attempt=1, text="x", status=status, updated_at=now - age)

    assert repo.effective_status(make("pending", timedelta(minutes=1)), now) == "pending"
    assert repo.effective_status(make("pending", PENDING_STALE_AFTER * 2), now) == "failed"
    assert repo.effective_status(make("ok", timedelta(hours=1)), now) == "ok"
    assert repo.effective_status(make("failed", timedelta(0)), now) == "failed"


async def test_deleting_session_cascades_to_items_and_attempts(db: AsyncSession) -> None:
    item = await _first_item(db)
    await repo.insert_attempt(db, item.id, 1, "a")
    await db.execute(text("DELETE FROM sessions WHERE id = :id"), {"id": item.session_id})
    await db.commit()
    for model in (WritingItem, WritingAttempt):
        count = (await db.execute(select(func.count()).select_from(model))).scalar_one()
        assert count == 0
