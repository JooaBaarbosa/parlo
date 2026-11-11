import asyncio
import random
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import Receive, Scope, Send

from parlo.api.schemas import (
    AnalysisOut,
    CreateSessionIn,
    MessageOut,
    SessionDetailOut,
    SessionOut,
    SessionSummaryOut,
    TurnIn,
    WritingItemOut,
    WritingTaskOut,
    WritingWordOut,
)
from parlo.api.sse import format_event
from parlo.auth.actors import Actor, get_actor, get_settings_dep, require_owner
from parlo.auth.demo import ensure_demo_budget
from parlo.config import Settings
from parlo.db import get_db
from parlo.reports.generator import Report, finish_and_report
from parlo.scenarios.loader import Scenario
from parlo.sessions import repository as repo
from parlo.sessions.models import SessionRow
from parlo.sessions.turn_lock import TurnLock, try_turn_lock
from parlo.tutor.engine import (
    AnalysisReady,
    SessionFinished,
    TurnEvent,
    TurnFailed,
    TurnLimits,
    TutorDelta,
    TutorDeps,
    TutorDone,
    retry_reply,
    start_turn,
)
from parlo.vocab.selection import pick_target_words
from parlo.writing import repository as writing_repo
from parlo.writing.report import WritingReport, finish_writing_and_report
from parlo.writing.schemas import attempt_out

router = APIRouter()

_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

DbDep = Annotated[AsyncSession, Depends(get_db)]
ActorDep = Annotated[Actor, Depends(get_actor)]


def _conflict(code: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code})


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "session_not_found"})


def _scenarios(request: Request) -> dict[str, Scenario]:
    scenarios: dict[str, Scenario] = request.app.state.scenarios
    return scenarios


def _deps(request: Request) -> TutorDeps:
    deps: TutorDeps = request.app.state.tutor_deps
    return deps


def _turn_limit(session: SessionRow) -> int:
    if session.owner_kind == "visitor":
        return TurnLimits.DEMO_MAX_TURNS
    return TurnLimits.OWNER_MAX_TURNS


def _session_out(request: Request, session: SessionRow) -> SessionOut:
    scenario = _scenarios(request)[session.scenario_id]
    limit = _turn_limit(session)
    return SessionOut.model_validate(
        {
            "id": session.id,
            "kind": session.kind,
            "scenario": {"id": scenario.id, "title": scenario.title, "type": scenario.type},
            "level": session.level,
            "status": session.status,
            "target_words": [
                {"id": w.id, "word": w.word, "ipa": w.ipa, "definition": w.definition}
                for w in session.words
            ],
            "turn_limit": limit,
        }
    )


async def _owned_session(db: AsyncSession, actor: Actor, session_id: uuid.UUID) -> SessionRow:
    session = await repo.get_session(db, session_id)
    if session is None:
        raise _not_found()
    if actor.kind == "owner":
        visible = session.owner_kind == "owner"
    else:
        visible = session.owner_kind == "visitor" and session.visitor_id == actor.visitor_id
    if not visible:
        raise _not_found()
    return session


@router.post("/api/sessions", status_code=201)
async def create_session(
    body: CreateSessionIn,
    request: Request,
    db: DbDep,
    actor: ActorDep,
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> SessionOut:
    scenario = _scenarios(request).get(body.scenario_id)
    if scenario is None or body.level not in scenario.levels:
        raise HTTPException(status_code=422, detail={"code": "invalid_scenario_or_level"})
    mastered: set[int] = set()
    if actor.kind == "visitor":
        existing = await db.execute(
            select(SessionRow.id)
            .where(SessionRow.visitor_id == actor.visitor_id, SessionRow.kind == body.kind)
            .limit(1)
        )
        if existing.first() is not None:
            raise _conflict("demo_session_used")
        await ensure_demo_budget(db, settings)
    else:
        mastered = await repo.get_mastered_word_ids(db)
    words = await pick_target_words(
        db,
        level=body.level,
        categories=scenario.categories,
        mastered_ids=mastered,
        rng=random.Random(),
    )
    row = await repo.create_session(
        db,
        owner_kind=actor.kind,
        visitor_id=actor.visitor_id,
        scenario_id=scenario.id,
        level=body.level,
        word_ids=[w.id for w in words],
        kind=body.kind,
    )
    created = await repo.get_session(db, row.id)
    assert created is not None
    return _session_out(request, created)


@router.get("/api/sessions")
async def list_sessions(
    request: Request, db: DbDep, _: Annotated[Actor, Depends(require_owner)]
) -> list[SessionSummaryOut]:
    scenarios = _scenarios(request)
    return [
        SessionSummaryOut.model_validate(
            {
                "id": s.id,
                "kind": s.kind,
                "scenario_title": scenarios[s.scenario_id].title,
                "level": s.level,
                "status": s.status,
                "created_at": s.created_at,
            }
        )
        for s in await repo.list_owner_sessions(db)
    ]


@router.get("/api/sessions/{session_id}")
async def get_session(
    session_id: uuid.UUID, request: Request, db: DbDep, actor: ActorDep
) -> SessionDetailOut:
    session = await _owned_session(db, actor, session_id)
    base = _session_out(request, session)
    if session.kind == "writing":
        return SessionDetailOut(
            **base.model_dump(),
            messages=[],
            analyses=[],
            items=await _writing_items(db, session),
            writing_task=_writing_task(request, session),
        )
    messages = await repo.list_messages(db, session.id)
    hide_analyses = base.scenario.type == "interview" and session.status == "active"
    analyses = [] if hide_analyses else await repo.list_analyses(db, session.id)
    return SessionDetailOut(
        **base.model_dump(),
        messages=[MessageOut(id=m.id, role=m.role, content=m.content) for m in messages],
        analyses=[
            AnalysisOut(
                message_id=a.message_id,
                status=a.status,
                corrections=a.corrections,
                word_usage=a.word_usage,
            )
            for a in analyses
        ],
        items=[],
        writing_task=None,
    )


async def _writing_items(db: AsyncSession, session: SessionRow) -> list[WritingItemOut]:
    now = datetime.now(UTC)
    words = {w.id: w for w in session.words}
    names_by_id = {w.id: w.word for w in session.words}
    items: list[WritingItemOut] = []
    for item in await writing_repo.list_items(db, session.id):
        word = words.get(item.word_id) if item.word_id is not None else None
        items.append(
            WritingItemOut.model_validate(
                {
                    "position": item.position,
                    "kind": item.kind,
                    "word": (
                        WritingWordOut(
                            id=word.id,
                            word=word.word,
                            ipa=word.ipa,
                            definition=word.definition,
                            example=word.examples[0] if word.examples else "",
                        )
                        if word is not None
                        else None
                    ),
                    "attempts": [attempt_out(a, now, names_by_id) for a in item.attempts],
                }
            )
        )
    return items


def _writing_task(request: Request, session: SessionRow) -> WritingTaskOut:
    task = _scenarios(request)[session.scenario_id].writing_task
    level = task.words[session.level]  # type: ignore[index]
    return WritingTaskOut(
        genre=task.genre, instruction=task.instruction, min_words=level.min, max_words=level.max
    )


def _sse_payload(event: TurnEvent, session: SessionRow) -> tuple[str, dict[str, object]]:
    match event:
        case TutorDelta(text=text):
            return "tutor_delta", {"text": text}
        case TutorDone(message_id=message_id):
            return "tutor_done", {"message_id": message_id}
        case AnalysisReady(message_id=message_id, status=status, analysis=analysis):
            ids = {w.word.strip().lower(): w.id for w in session.words}
            return "analysis", {
                "message_id": message_id,
                "status": status,
                "corrections": [c.model_dump() for c in analysis.corrections] if analysis else [],
                "word_usage": (
                    [
                        {"word_id": ids[u.word.strip().lower()], "status": u.status}
                        for u in analysis.word_usage
                    ]
                    if analysis
                    else []
                ),
            }
        case TurnFailed(code=code):
            return "error", {"code": code}
        case SessionFinished():
            return "session_finished", {}


async def _emit(event: TurnEvent, session: SessionRow, deps: TutorDeps) -> str:
    if isinstance(event, SessionFinished):
        # The report must exist before the client is told to open it. Shielded so a
        # disconnect cannot cancel the finishing halfway.
        await asyncio.shield(deps.spawn(finish_and_report(deps, session.id)))
    return format_event(*_sse_payload(event, session))


async def _stream(
    events: AsyncIterator[TurnEvent], first: TurnEvent, session: SessionRow, deps: TutorDeps
) -> AsyncIterator[str]:
    try:
        yield await _emit(first, session, deps)
        async for event in events:
            yield await _emit(event, session, deps)
    finally:
        aclose = getattr(events, "aclose", None)
        if aclose is not None:
            await aclose()


class _LockedStreamingResponse(StreamingResponse):
    """Releases the session's turn lock once the response ends, however it ends."""

    def __init__(self, content: AsyncIterator[str], lock: TurnLock) -> None:
        super().__init__(content, media_type="text/event-stream", headers=_SSE_HEADERS)
        self._lock = lock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._lock.release()


async def _sse_response(
    events: AsyncIterator[TurnEvent], session: SessionRow, deps: TutorDeps, lock: TurnLock
) -> StreamingResponse:
    """Pull the first event before responding so budget/conflict errors become real HTTP errors.
    Call inside `_release_on_error(lock)`; a returned stream owns the lock from then on."""
    try:
        first = await anext(events)
    except StopAsyncIteration:
        await lock.release()
        return StreamingResponse(iter(()), media_type="text/event-stream", headers=_SSE_HEADERS)
    except IntegrityError:
        raise _conflict("turn_in_progress") from None
    return _LockedStreamingResponse(_stream(events, first, session, deps), lock)


@asynccontextmanager
async def _release_on_error(lock: TurnLock) -> AsyncIterator[None]:
    try:
        yield
    except BaseException:
        await lock.release()
        raise


async def _locked_session(
    request: Request, db: AsyncSession, actor: Actor, session_id: uuid.UUID
) -> tuple[SessionRow, TurnLock]:
    """Owned, active conversation session reloaded under its turn lock. 409 wrong_session_kind
    for a writing session (checked before locking); 409 turn_in_progress when another turn or
    retry of the same session holds the lock."""
    owned = await _owned_session(db, actor, session_id)
    if owned.kind != "conversation":
        raise _conflict("wrong_session_kind")
    lock = await try_turn_lock(request.app.state.engine, session_id)
    if lock is None:
        raise _conflict("turn_in_progress")
    async with _release_on_error(lock):
        session = await repo.get_session(db, session_id)
        if session is None:
            raise _not_found()
        if session.status == "finished":
            raise _conflict("session_finished")
    return session, lock


@router.post("/api/sessions/{session_id}/turns")
async def post_turn(
    session_id: uuid.UUID, body: TurnIn, request: Request, db: DbDep, actor: ActorDep
) -> StreamingResponse:
    session, lock = await _locked_session(request, db, actor, session_id)
    deps = _deps(request)
    async with _release_on_error(lock):
        last = await repo.last_message(db, session.id)
        if last is not None and last.role == "user":
            raise _conflict("turn_in_progress")
        if await repo.count_user_turns(db, session.id) >= _turn_limit(session):
            await finish_and_report(deps, session.id)
            raise _conflict("session_finished")
        # Give the request's connection back to the pool before the long-lived stream.
        await db.close()
        return await _sse_response(start_turn(deps, session, body.text), session, deps, lock)


@router.post("/api/sessions/{session_id}/turns/retry")
async def retry_turn(
    session_id: uuid.UUID, request: Request, db: DbDep, actor: ActorDep
) -> StreamingResponse:
    session, lock = await _locked_session(request, db, actor, session_id)
    deps = _deps(request)
    async with _release_on_error(lock):
        last = await repo.last_message(db, session.id)
        if last is None or last.role != "user":
            raise _conflict("nothing_to_retry")
        await db.close()
        return await _sse_response(retry_reply(deps, session), session, deps, lock)


async def _report(deps: TutorDeps, session: SessionRow) -> Report | WritingReport:
    if session.kind == "writing":
        return await finish_writing_and_report(deps, session.id)
    return await finish_and_report(deps, session.id)


@router.post("/api/sessions/{session_id}/finish")
async def finish_session(
    session_id: uuid.UUID, request: Request, db: DbDep, actor: ActorDep
) -> Report | WritingReport:
    session = await _owned_session(db, actor, session_id)
    return await _report(_deps(request), session)


@router.get("/api/sessions/{session_id}/report")
async def get_report(
    session_id: uuid.UUID, request: Request, db: DbDep, actor: ActorDep
) -> Report | WritingReport:
    session = await _owned_session(db, actor, session_id)
    if session.status != "finished":
        raise HTTPException(status_code=404, detail={"code": "report_not_ready"})
    return await _report(_deps(request), session)
