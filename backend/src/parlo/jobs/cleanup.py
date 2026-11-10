from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.auth.models import Visitor

RETENTION = timedelta(hours=24)


async def purge_expired_visitors(db: AsyncSession, now: datetime) -> int:
    """Delete visitors older than 24h; FK cascades remove their sessions and children.

    llm_usage rows survive with session_id nulled (FK SET NULL) so the daily budget holds.
    """
    result = await db.execute(delete(Visitor).where(Visitor.created_at < now - RETENTION))
    await db.commit()
    return result.rowcount  # type: ignore[attr-defined,no-any-return]
