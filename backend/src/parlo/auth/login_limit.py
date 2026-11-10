from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.auth.models import LoginFailure

MAX_LOGIN_FAILURES = 10
LOGIN_FAILURE_WINDOW = timedelta(minutes=15)


async def ensure_login_not_rate_limited(db: AsyncSession, ip: str) -> None:
    """Checked before the password, so a locked-out IP cannot keep guessing."""
    since = datetime.now(UTC) - LOGIN_FAILURE_WINDOW
    count = (
        await db.execute(
            select(func.count())
            .select_from(LoginFailure)
            .where(LoginFailure.ip == ip, LoginFailure.created_at >= since)
        )
    ).scalar_one()
    if count >= MAX_LOGIN_FAILURES:
        raise HTTPException(status_code=429, detail={"code": "login_rate_limited"})


async def record_login_failure(db: AsyncSession, ip: str) -> None:
    db.add(LoginFailure(ip=ip))
    await db.commit()
