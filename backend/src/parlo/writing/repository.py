import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from parlo.writing.models import PENDING_STALE_AFTER, AttemptStatus, WritingAttempt, WritingItem


async def list_items(db: AsyncSession, session_id: uuid.UUID) -> list[WritingItem]:
    result = await db.execute(
        select(WritingItem)
        .where(WritingItem.session_id == session_id)
        .order_by(WritingItem.position)
        .options(selectinload(WritingItem.attempts))
        .execution_options(populate_existing=True)
    )
    return list(result.scalars())


async def get_item(db: AsyncSession, session_id: uuid.UUID, position: int) -> WritingItem | None:
    result = await db.execute(
        select(WritingItem)
        .where(WritingItem.session_id == session_id, WritingItem.position == position)
        .options(selectinload(WritingItem.attempts))
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def insert_attempt(
    db: AsyncSession, item_id: int, attempt: int, text: str
) -> WritingAttempt | None:
    """Insert a pending attempt; None when that attempt number already exists for the item."""
    result = await db.execute(
        insert(WritingAttempt)
        .values(item_id=item_id, attempt=attempt, text=text, status="pending")
        .on_conflict_do_nothing(index_elements=[WritingAttempt.item_id, WritingAttempt.attempt])
        .returning(WritingAttempt)
    )
    row = result.scalar_one_or_none()
    await db.commit()
    return row


async def complete_attempt(
    db: AsyncSession,
    attempt_id: int,
    *,
    status: Literal["ok", "failed"],
    feedback: dict[str, Any] | None,
) -> None:
    await db.execute(
        update(WritingAttempt)
        .where(WritingAttempt.id == attempt_id)
        .values(status=status, feedback=feedback, updated_at=func.now())
    )
    await db.commit()


async def claim_retry(db: AsyncSession, attempt_id: int, now: datetime) -> bool:
    """Atomically take a failed (or stale pending) attempt back to pending; True if won."""
    result = await db.execute(
        update(WritingAttempt)
        .where(
            WritingAttempt.id == attempt_id,
            (WritingAttempt.status == "failed")
            | (
                (WritingAttempt.status == "pending")
                & (WritingAttempt.updated_at < now - PENDING_STALE_AFTER)
            ),
        )
        .values(status="pending", updated_at=now)
        .returning(WritingAttempt.id)
    )
    claimed = result.scalar_one_or_none() is not None
    await db.commit()
    return claimed


def effective_status(attempt: WritingAttempt, now: datetime) -> AttemptStatus:
    if attempt.status == "pending" and attempt.updated_at < now - PENDING_STALE_AFTER:
        return "failed"
    return attempt.status  # type: ignore[return-value]
