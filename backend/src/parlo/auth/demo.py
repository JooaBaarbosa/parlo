from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.auth.models import Visitor
from parlo.config import Settings
from parlo.sessions.repository import demo_spend_since

MAX_VISITORS_PER_IP = 3


async def ensure_demo_budget(db: AsyncSession, settings: Settings) -> None:
    start_of_day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if await demo_spend_since(db, start_of_day) >= settings.demo_daily_budget_usd:
        raise HTTPException(status_code=429, detail={"code": "demo_budget_exhausted"})


async def ensure_ip_not_rate_limited(db: AsyncSession, ip: str) -> None:
    # Serialize concurrent starts from one IP until the caller commits the new visitor.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:ip))"), {"ip": ip})
    since = datetime.now(UTC) - timedelta(hours=24)
    count = (
        await db.execute(
            select(func.count())
            .select_from(Visitor)
            .where(Visitor.ip == ip, Visitor.created_at >= since)
        )
    ).scalar_one()
    if count >= MAX_VISITORS_PER_IP:
        raise HTTPException(status_code=429, detail={"code": "demo_rate_limited"})
