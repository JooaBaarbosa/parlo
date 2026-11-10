"""Per-session turn lock: only one turn or retry streams per session at a time.

A Postgres session-level advisory lock taken with pg_try_advisory_lock on a dedicated
connection, held until the stream ends. Advisory locks live in the database, so the lock
holds across uvicorn workers and processes, not only inside one worker.
"""

import uuid

import anyio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

# Two-key form: its key space never overlaps the single-key advisory locks used elsewhere.
_TRY_LOCK = text("SELECT pg_try_advisory_lock(hashtext('parlo:turn'), hashtext(:sid))")
_UNLOCK = text("SELECT pg_advisory_unlock(hashtext('parlo:turn'), hashtext(:sid))")


class TurnLock:
    def __init__(self, conn: AsyncConnection, session_id: uuid.UUID) -> None:
        self._conn: AsyncConnection | None = conn
        self._sid = str(session_id)

    async def release(self) -> None:
        """Idempotent; shielded so a cancelled (disconnected) request still releases."""
        conn, self._conn = self._conn, None
        if conn is None:
            return
        with anyio.CancelScope(shield=True):
            try:
                await conn.execute(_UNLOCK, {"sid": self._sid})
                await conn.commit()
            except Exception:
                # Never return a connection that may still hold the lock to the pool.
                await conn.invalidate()
            finally:
                await conn.close()


async def try_turn_lock(engine: AsyncEngine, session_id: uuid.UUID) -> TurnLock | None:
    """The lock, or None when another turn of this session holds it."""
    conn = await engine.connect()
    try:
        acquired = (await conn.execute(_TRY_LOCK, {"sid": str(session_id)})).scalar_one()
        await conn.commit()
    except BaseException:
        # The lock may already be held (e.g. cancelled during commit): drop the connection
        # instead of pooling it, which also ends its advisory locks.
        with anyio.CancelScope(shield=True):
            try:
                await conn.invalidate()
            finally:
                await conn.close()
        raise
    if not acquired:
        await conn.close()
        return None
    return TurnLock(conn, session_id)
