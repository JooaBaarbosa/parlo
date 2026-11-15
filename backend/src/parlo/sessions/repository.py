import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from parlo.llm.base import Usage
from parlo.scenarios.loader import Level
from parlo.sessions.models import (
    Analysis,
    LLMUsage,
    Message,
    OwnerKind,
    SessionKind,
    SessionRow,
    SessionWord,
    WordProgress,
)
from parlo.writing.models import WritingItem

WordStatus = Literal["used_correctly", "used_incorrectly", "not_used"]

MASTERED_THRESHOLD = 3
WRITING_SENTENCE_COUNT = 6

_COUNTER_BY_STATUS = {
    "used_correctly": "correct_count",
    "used_incorrectly": "incorrect_count",
    "not_used": "unused_count",
}


async def create_session(
    db: AsyncSession,
    *,
    owner_kind: OwnerKind,
    visitor_id: uuid.UUID | None,
    scenario_id: str,
    level: Level,
    word_ids: list[int],
    kind: SessionKind = "conversation",
) -> SessionRow:
    if kind == "writing" and len(word_ids) != WRITING_SENTENCE_COUNT:
        raise ValueError(f"a writing session needs exactly {WRITING_SENTENCE_COUNT} words")
    row = SessionRow(
        owner_kind=owner_kind,
        visitor_id=visitor_id,
        scenario_id=scenario_id,
        level=level,
        kind=kind,
    )
    db.add(row)
    await db.flush()
    db.add_all(SessionWord(session_id=row.id, word_id=wid) for wid in word_ids)
    if kind == "writing":
        db.add_all(
            WritingItem(session_id=row.id, position=pos, kind="sentence", word_id=wid)
            for pos, wid in enumerate(word_ids)
        )
        db.add(
            WritingItem(
                session_id=row.id, position=WRITING_SENTENCE_COUNT, kind="task", word_id=None
            )
        )
    await db.commit()
    return row


async def get_session(db: AsyncSession, session_id: uuid.UUID) -> SessionRow | None:
    result = await db.execute(
        select(SessionRow)
        .where(SessionRow.id == session_id)
        .options(selectinload(SessionRow.words))
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def add_message(
    db: AsyncSession, session_id: uuid.UUID, role: Literal["user", "tutor"], content: str
) -> Message:
    next_position = (
        select(func.coalesce(func.max(Message.position), 0) + 1)
        .where(Message.session_id == session_id)
        .scalar_subquery()
    )
    result = await db.execute(
        insert(Message)
        .values(session_id=session_id, role=role, content=content, position=next_position)
        .returning(Message)
    )
    message = result.scalar_one()
    await db.commit()
    return message


async def list_messages(db: AsyncSession, session_id: uuid.UUID) -> list[Message]:
    result = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.position)
    )
    return list(result.scalars())


async def last_message(db: AsyncSession, session_id: uuid.UUID) -> Message | None:
    result = await db.execute(
        select(Message)
        .where(Message.session_id == session_id)
        .order_by(Message.position.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def count_user_turns(db: AsyncSession, session_id: uuid.UUID) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(Message)
        .where(Message.session_id == session_id, Message.role == "user")
    )
    return result.scalar_one()


async def save_analysis(
    db: AsyncSession,
    *,
    message_id: int,
    status: Literal["ok", "unavailable"],
    corrections: list[dict[str, Any]],
    word_usage: list[dict[str, Any]],
) -> None:
    stmt = insert(Analysis).values(
        message_id=message_id, status=status, corrections=corrections, word_usage=word_usage
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[Analysis.message_id],
        set_={
            "status": stmt.excluded.status,
            "corrections": stmt.excluded.corrections,
            "word_usage": stmt.excluded.word_usage,
        },
    )
    await db.execute(stmt)
    await db.commit()


async def list_analyses(db: AsyncSession, session_id: uuid.UUID) -> list[Analysis]:
    result = await db.execute(
        select(Analysis)
        .join(Message, Message.id == Analysis.message_id)
        .where(Message.session_id == session_id)
        .order_by(Message.position)
        .execution_options(populate_existing=True)
    )
    return list(result.scalars())


async def finish_session(
    db: AsyncSession, session_id: uuid.UUID, feedback: dict[str, Any], *, commit: bool = True
) -> None:
    await db.execute(
        update(SessionRow)
        .where(SessionRow.id == session_id)
        .values(status="finished", finished_at=datetime.now(UTC), report_feedback=feedback)
    )
    if commit:
        await db.commit()


async def record_usage(
    db: AsyncSession,
    *,
    session_id: uuid.UUID | None,
    owner_kind: OwnerKind,
    usage: Usage,
    cost: Decimal,
    commit: bool = True,
) -> int | None:
    """Add a usage row; returns its id when committed (`commit=False` leaves it pending)."""
    row = LLMUsage(
        session_id=session_id,
        owner_kind=owner_kind,
        model=usage.model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        estimated_cost=cost,
    )
    db.add(row)
    if not commit:
        return None
    await db.commit()
    return row.id


async def settle_usage(db: AsyncSession, usage_id: int, *, usage: Usage, cost: Decimal) -> None:
    """Replace a reservation's estimated tokens and cost with the actual ones."""
    await db.execute(
        update(LLMUsage)
        .where(LLMUsage.id == usage_id)
        .values(
            model=usage.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            cache_write_tokens=usage.cache_write_tokens,
            estimated_cost=cost,
        )
    )
    await db.commit()


async def demo_spend_since(db: AsyncSession, since: datetime) -> Decimal:
    result = await db.execute(
        select(func.coalesce(func.sum(LLMUsage.estimated_cost), 0)).where(
            LLMUsage.owner_kind == "visitor", LLMUsage.created_at >= since
        )
    )
    return Decimal(result.scalar_one())


async def get_mastered_word_ids(db: AsyncSession) -> set[int]:
    result = await db.execute(
        select(WordProgress.word_id).where(WordProgress.correct_count >= MASTERED_THRESHOLD)
    )
    return set(result.scalars())


async def apply_word_progress(
    db: AsyncSession, statuses: dict[int, WordStatus], *, commit: bool = True
) -> None:
    for word_id, status in statuses.items():
        counter = _COUNTER_BY_STATUS[status]
        stmt = insert(WordProgress).values(word_id=word_id, **{counter: 1})
        stmt = stmt.on_conflict_do_update(
            index_elements=[WordProgress.word_id],
            set_={
                counter: getattr(WordProgress, counter) + 1,
                "last_seen_at": func.now(),
            },
        )
        await db.execute(stmt)
    if commit:
        await db.commit()


async def list_owner_sessions(db: AsyncSession) -> list[SessionRow]:
    result = await db.execute(
        select(SessionRow)
        .where(SessionRow.owner_kind == "owner")
        .order_by(SessionRow.created_at.desc(), SessionRow.id)
    )
    return list(result.scalars())
