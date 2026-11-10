from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.auth.models import LoginFailure, Visitor
from parlo.jobs.cleanup import purge_expired_visitors, purge_old_login_failures
from parlo.sessions import repository as repo
from parlo.sessions.models import LLMUsage, Message, SessionRow

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)


async def _visitor_with_session(db: AsyncSession, age: timedelta) -> tuple[Visitor, SessionRow]:
    visitor = Visitor(ip="1.2.3.4", created_at=NOW - age)
    db.add(visitor)
    await db.commit()
    session = await repo.create_session(
        db,
        owner_kind="visitor",
        visitor_id=visitor.id,
        scenario_id="cafe",
        level="beginner",
        word_ids=[],
    )
    db.add(Message(session_id=session.id, role="user", content="hi", position=0))
    await db.commit()
    return visitor, session


async def _count(db: AsyncSession, model: type) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_purges_visitors_older_than_24h(db: AsyncSession) -> None:
    await _visitor_with_session(db, timedelta(hours=25))
    assert await purge_expired_visitors(db, NOW) == 1
    assert await _count(db, Visitor) == 0
    assert await _count(db, SessionRow) == 0
    assert await _count(db, Message) == 0


async def test_keeps_recent_visitors(db: AsyncSession) -> None:
    await _visitor_with_session(db, timedelta(hours=23))
    assert await purge_expired_visitors(db, NOW) == 0
    assert await _count(db, Visitor) == 1
    assert await _count(db, SessionRow) == 1


async def test_keeps_owner_sessions(db: AsyncSession) -> None:
    await repo.create_session(
        db, owner_kind="owner", visitor_id=None, scenario_id="cafe", level="beginner", word_ids=[]
    )
    assert await purge_expired_visitors(db, NOW + timedelta(days=30)) == 0
    assert await _count(db, SessionRow) == 1


async def test_keeps_llm_usage_rows_after_purge(db: AsyncSession) -> None:
    _, session = await _visitor_with_session(db, timedelta(hours=30))
    db.add(
        LLMUsage(
            session_id=session.id,
            owner_kind="visitor",
            model="claude-haiku-5-5",
            input_tokens=10,
            output_tokens=5,
            estimated_cost=Decimal("0.5"),
        )
    )
    await db.commit()
    await purge_expired_visitors(db, NOW)
    db.expire_all()
    rows = (await db.execute(select(LLMUsage))).scalars().all()
    assert len(rows) == 1
    assert rows[0].session_id is None
    assert rows[0].estimated_cost == Decimal("0.5")


async def test_purges_login_failures_older_than_24h(db: AsyncSession) -> None:
    db.add_all(
        [
            LoginFailure(ip="1.2.3.4", created_at=NOW - timedelta(hours=25)),
            LoginFailure(ip="1.2.3.4", created_at=NOW - timedelta(hours=1)),
        ]
    )
    await db.commit()

    assert await purge_old_login_failures(db, NOW) == 1
    assert await _count(db, LoginFailure) == 1
