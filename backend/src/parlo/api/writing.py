import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.api.schemas import AttemptIn, AttemptOut
from parlo.api.sessions import ActorDep, DbDep, _conflict, _deps, _owned_session
from parlo.auth.actors import Actor
from parlo.sessions.models import SessionRow
from parlo.writing import repository as repo
from parlo.writing.engine import SENTENCE_MAX_CHARS, evaluate_attempt
from parlo.writing.models import WritingAttempt, WritingItem
from parlo.writing.schemas import attempt_out

router = APIRouter()


async def _writing_item(
    db: AsyncSession, actor: Actor, session_id: uuid.UUID, position: int
) -> tuple[SessionRow, WritingItem]:
    """The actor's active writing session and one of its items, or the matching 404/409."""
    session = await _owned_session(db, actor, session_id)
    if session.kind != "writing":
        raise _conflict("wrong_session_kind")
    if session.status == "finished":
        raise _conflict("session_finished")
    item = await repo.get_item(db, session.id, position)
    if item is None:
        raise HTTPException(status_code=404, detail={"code": "item_not_found"})
    return session, item


def _next_attempt_number(item: WritingItem, now: datetime) -> int:
    """1 for a fresh item, 2 for a rewrite over a corrected first attempt; 409 otherwise."""
    if not item.attempts:
        return 1
    if len(item.attempts) >= 2:
        raise _conflict("no_more_attempts")
    match repo.effective_status(item.attempts[0], now):
        case "failed":
            raise _conflict("retry_required")
        case "pending":
            raise _conflict("attempt_in_progress")
        case "ok":
            return 2


def _out(session: SessionRow, attempt: WritingAttempt, now: datetime) -> AttemptOut:
    return attempt_out(attempt, now, {w.id: w.word for w in session.words})


@router.post("/api/sessions/{session_id}/items/{position}/attempts", status_code=201)
async def post_attempt(
    session_id: uuid.UUID,
    position: int,
    body: AttemptIn,
    request: Request,
    db: DbDep,
    actor: ActorDep,
) -> AttemptOut:
    now = datetime.now(UTC)
    session, item = await _writing_item(db, actor, session_id, position)
    if item.kind == "sentence" and len(body.text) > SENTENCE_MAX_CHARS:
        raise HTTPException(status_code=422, detail={"code": "text_too_long"})
    number = _next_attempt_number(item, now)
    attempt = await repo.insert_attempt(db, item.id, number, body.text)
    if attempt is None:
        raise _conflict("attempt_in_progress")
    previous = item.attempts[0] if number == 2 else None
    # Give the request's connection back to the pool before the slow LLM call.
    await db.close()
    done = await evaluate_attempt(_deps(request), session, item, attempt, previous)
    return _out(session, done, now)


@router.post("/api/sessions/{session_id}/items/{position}/attempts/retry")
async def retry_attempt(
    session_id: uuid.UUID,
    position: int,
    request: Request,
    db: DbDep,
    actor: ActorDep,
) -> AttemptOut:
    now = datetime.now(UTC)
    session, item = await _writing_item(db, actor, session_id, position)
    if not item.attempts or not await repo.claim_retry(db, item.attempts[-1].id, now):
        raise _conflict("nothing_to_retry")
    attempt = await db.get(WritingAttempt, item.attempts[-1].id, populate_existing=True)
    assert attempt is not None
    previous = item.attempts[0] if attempt.attempt == 2 else None
    await db.close()
    done = await evaluate_attempt(_deps(request), session, item, attempt, previous)
    return _out(session, done, now)
