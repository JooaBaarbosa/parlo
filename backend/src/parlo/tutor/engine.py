import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Coroutine
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from parlo.config import Settings
from parlo.llm.base import (
    ChatMessage,
    LLMClient,
    LLMError,
    StreamDone,
    SystemPrompt,
    TextDelta,
    Usage,
)
from parlo.scenarios.loader import Scenario
from parlo.sessions import repository as repo
from parlo.sessions.models import Message, OwnerKind, SessionRow
from parlo.tutor.analysis import Correction, TurnAnalysis, WordUsage, normalize_word_usage
from parlo.tutor.prompts import analysis_system, tutor_system
from parlo.tutor.spend import CallMeter, open_meter

logger = logging.getLogger(__name__)


class TurnLimits:
    OWNER_MAX_TURNS = 30
    DEMO_MAX_TURNS = 8


HISTORY_MAX_MESSAGES = 20
REPLY_MAX_TOKENS = 400
ANALYSIS_MAX_TOKENS = 1024


@dataclass(frozen=True)
class TutorDelta:
    text: str


@dataclass(frozen=True)
class TutorDone:
    message_id: int


@dataclass(frozen=True)
class AnalysisReady:
    message_id: int
    status: Literal["ok", "unavailable"]
    analysis: TurnAnalysis | None


@dataclass(frozen=True)
class TurnFailed:
    code: Literal["reply_failed"] = "reply_failed"


@dataclass(frozen=True)
class SessionFinished:
    pass


type TurnEvent = TutorDelta | TutorDone | AnalysisReady | TurnFailed | SessionFinished


@dataclass
class TutorDeps:
    llm: LLMClient
    session_factory: async_sessionmaker[AsyncSession]
    settings: Settings
    scenarios: dict[str, Scenario]
    background_tasks: set[asyncio.Task[Any]] = field(default_factory=set)

    def spawn[T](self, coro: Coroutine[Any, Any, T]) -> asyncio.Task[T]:
        """Run `coro` as a task that is kept alive even if the caller goes away."""
        task = asyncio.create_task(coro)
        self.background_tasks.add(task)
        task.add_done_callback(self.background_tasks.discard)
        task.add_done_callback(_log_failure)
        return task

    async def meter(
        self,
        *,
        session_id: uuid.UUID,
        owner_kind: OwnerKind,
        model: str,
        system: SystemPrompt,
        messages: list[ChatMessage],
        max_tokens: int,
    ) -> CallMeter:
        """Open the spend meter for one LLM call; raises HTTPException 429 for a refused visitor."""
        return await open_meter(
            self.session_factory,
            self.settings,
            session_id=session_id,
            owner_kind=owner_kind,
            model=model,
            system=system,
            messages=messages,
            max_tokens=max_tokens,
        )

    async def drain(self) -> None:
        """Wait for every tracked task, including retries scheduled while waiting."""
        while self.background_tasks:
            await asyncio.gather(*self.background_tasks, return_exceptions=True)


def _log_failure(task: asyncio.Task[Any]) -> None:
    if not task.cancelled() and (exc := task.exception()) is not None:
        logger.exception("background task failed", exc_info=exc)


@dataclass(frozen=True)
class _TurnContext:
    session_id: uuid.UUID
    owner_kind: OwnerKind
    model: str
    scenario: Scenario
    max_turns: int
    reply_system: SystemPrompt
    analysis_system: SystemPrompt
    targets: dict[str, int]


def _context(deps: TutorDeps, session: SessionRow) -> _TurnContext:
    visitor = session.owner_kind == "visitor"
    scenario = deps.scenarios[session.scenario_id]
    words = list(session.words)
    return _TurnContext(
        session_id=session.id,
        owner_kind="visitor" if visitor else "owner",
        model=deps.settings.demo_model if visitor else deps.settings.owner_model,
        scenario=scenario,
        max_turns=TurnLimits.DEMO_MAX_TURNS if visitor else TurnLimits.OWNER_MAX_TURNS,
        reply_system=tutor_system(scenario, session.level, words),
        analysis_system=analysis_system(session.level, words),
        targets={w.word.strip().lower(): w.id for w in words},
    )


def _chat(messages: list[Message]) -> list[ChatMessage]:
    return [
        ChatMessage(role="user" if m.role == "user" else "assistant", content=m.content)
        for m in messages
    ]


def _history(messages: list[ChatMessage]) -> list[ChatMessage]:
    """Last messages (at most HISTORY_MAX_MESSAGES), trimmed so the window starts with the user."""
    window = messages[-HISTORY_MAX_MESSAGES:]
    while window and window[0].role != "user":
        window = window[1:]
    return window


async def _meter(
    deps: TutorDeps,
    ctx: _TurnContext,
    system: SystemPrompt,
    history: list[ChatMessage],
    max_tokens: int,
) -> CallMeter:
    return await deps.meter(
        session_id=ctx.session_id,
        owner_kind=ctx.owner_kind,
        model=ctx.model,
        system=system,
        messages=history,
        max_tokens=max_tokens,
    )


async def start_turn(
    deps: TutorDeps, session: SessionRow, user_text: str
) -> AsyncIterator[TurnEvent]:
    ctx = _context(deps, session)
    async with deps.session_factory() as db:
        existing = _chat(await repo.list_messages(db, ctx.session_id))
    history = _history([*existing, ChatMessage(role="user", content=user_text)])
    # Metered before the user message is saved: a refused visitor leaves no dangling message.
    reply_meter = await _meter(deps, ctx, ctx.reply_system, history, REPLY_MAX_TOKENS)
    async with deps.session_factory() as db:
        user_message = await repo.add_message(db, ctx.session_id, "user", user_text)
    events = _run_reply_and_analysis(deps, ctx, history, reply_meter, user_message.id)
    async with aclosing(events) as stream:
        async for event in stream:
            yield event


async def retry_reply(deps: TutorDeps, session: SessionRow) -> AsyncIterator[TurnEvent]:
    ctx = _context(deps, session)
    async with deps.session_factory() as db:
        messages = await repo.list_messages(db, ctx.session_id)
    if not messages or messages[-1].role != "user":
        raise ValueError("retry_reply requires the last message to be from the user")
    history = _history(_chat(messages))
    reply_meter = await _meter(deps, ctx, ctx.reply_system, history, REPLY_MAX_TOKENS)
    events = _run_reply_and_analysis(deps, ctx, history, reply_meter, None)
    async with aclosing(events) as stream:
        async for event in stream:
            yield event


async def _run_reply_and_analysis(
    deps: TutorDeps,
    ctx: _TurnContext,
    history: list[ChatMessage],
    reply_meter: CallMeter,
    analyze_message_id: int | None,
) -> AsyncGenerator[TurnEvent]:
    """Stream the reply; when `analyze_message_id` is set, analyze that message concurrently."""
    analysis_task = (
        deps.spawn(_analyze(deps, ctx, history, analyze_message_id))
        if analyze_message_id is not None
        else None
    )

    async with aclosing(_stream_reply(deps, ctx, history, reply_meter)) as reply_events:
        async for event in reply_events:
            yield event

    if analysis_task is not None and analyze_message_id is not None:
        # Shield: cancelling the consumer (client disconnect) must not kill the analysis.
        result = await asyncio.shield(analysis_task)
        if ctx.scenario.type == "practice":
            status: Literal["ok", "unavailable"] = "ok" if result is not None else "unavailable"
            yield AnalysisReady(message_id=analyze_message_id, status=status, analysis=result)

    async with deps.session_factory() as db:
        turns = await repo.count_user_turns(db, ctx.session_id)
    if turns >= ctx.max_turns:
        yield SessionFinished()


async def _stream_reply(
    deps: TutorDeps, ctx: _TurnContext, history: list[ChatMessage], meter: CallMeter
) -> AsyncGenerator[TurnEvent]:
    """A visitor's reservation stays counted when the stream fails or the client disconnects."""
    parts: list[str] = []
    usage: Usage | None = None
    stream = meter.stream_text(deps.llm)
    try:
        async for chunk in stream:
            if isinstance(chunk, TextDelta):
                parts.append(chunk.text)
                yield TutorDelta(chunk.text)
            elif isinstance(chunk, StreamDone):
                usage = chunk.usage
    except LLMError:
        yield TurnFailed()
        return
    finally:
        aclose = getattr(stream, "aclose", None)
        if aclose is not None:
            await aclose()
    if usage is None:
        yield TurnFailed()
        return

    async with deps.session_factory() as db:
        tutor_message = await repo.add_message(db, ctx.session_id, "tutor", "".join(parts))
    await meter.record(usage)
    yield TutorDone(message_id=tutor_message.id)


async def _call_analysis(
    deps: TutorDeps, ctx: _TurnContext, history: list[ChatMessage]
) -> TurnAnalysis:
    """Raises HTTPException when a visitor call is refused, LLMError when the call fails."""
    meter = await _meter(deps, ctx, ctx.analysis_system, history, ANALYSIS_MAX_TOKENS)
    return await meter.structured(deps.llm, TurnAnalysis)


async def _save_ok(
    deps: TutorDeps, ctx: _TurnContext, message_id: int, analysis: TurnAnalysis
) -> TurnAnalysis:
    """Persist the analysis with word usage normalized to the session's target words."""
    word_usage = normalize_word_usage(analysis, ctx.targets)
    async with deps.session_factory() as db:
        await repo.save_analysis(
            db,
            message_id=message_id,
            status="ok",
            corrections=[c.model_dump() for c in analysis.corrections],
            word_usage=word_usage,
        )
    words_by_id = {word_id: word for word, word_id in ctx.targets.items()}
    return TurnAnalysis(
        corrections=analysis.corrections,
        word_usage=[
            WordUsage(word=words_by_id[u["word_id"]], status=u["status"]) for u in word_usage
        ],
    )


async def _analyze(
    deps: TutorDeps, ctx: _TurnContext, history: list[ChatMessage], message_id: int
) -> TurnAnalysis | None:
    refused = False
    for _ in range(2):
        try:
            analysis = await _call_analysis(deps, ctx, history)
        except LLMError:
            continue
        except HTTPException:
            refused = True  # demo budget or session call cap reached
            break
        return await _save_ok(deps, ctx, message_id, analysis)

    async with deps.session_factory() as db:
        await repo.save_analysis(
            db, message_id=message_id, status="unavailable", corrections=[], word_usage=[]
        )
    if not refused:
        deps.spawn(_retry_analysis_in_background(deps, ctx, history, message_id))
    return None


async def _retry_analysis_in_background(
    deps: TutorDeps, ctx: _TurnContext, history: list[ChatMessage], message_id: int
) -> None:
    try:
        analysis = await _call_analysis(deps, ctx, history)
    except LLMError, HTTPException:
        return  # failed again, or refused by the demo limits: stays unavailable
    await _save_ok(deps, ctx, message_id, analysis)


def _demo_corrections(text: str) -> list[Correction]:
    if "I is" not in text:
        return []
    return [
        Correction(
            original="I is",
            suggestion="I am",
            kind="grammar",
            explanation='Com o pronome "I", o verbo "to be" fica "am": "I am".',
        )
    ]


def _demo_writing_feedback(messages: list[ChatMessage]) -> BaseModel:
    """Reads the fixed `Target words:` / `Text:` format of `writing_messages`."""
    from parlo.writing.engine import WritingFeedback

    content = messages[-1].content
    first_line = content.split("\n", 1)[0]
    targets = [w.strip() for w in first_line.removeprefix("Target words:").split(",") if w.strip()]
    marker = "\nText:\n"
    text = content[content.rfind(marker) + len(marker) :] if marker in content else ""
    corrections = _demo_corrections(text)
    lowered = text.lower()
    improved = text
    for c in corrections:
        improved = improved.replace(c.original, c.suggestion)
    return WritingFeedback(
        verdict="needs_work" if corrections else "correct",
        corrections=corrections,
        word_usage=[
            WordUsage(word=w, status="used_correctly" if w.lower() in lowered else "not_used")
            for w in targets
        ],
        improved_version=improved,
        comment="Correção automática da demonstração.",
    )


def demo_responder(schema: type[BaseModel], messages: list[ChatMessage]) -> BaseModel:
    """Deterministic structured answers for the `fake` provider (local demo and e2e)."""
    # Imported here because the generator module imports this one.
    from parlo.reading.glossary import GlossEntry, PageGlossary
    from parlo.reports.generator import INTERVIEW_MARKER, InterviewAssessment, ReportFeedback
    from parlo.writing.engine import WritingFeedback

    if schema is TurnAnalysis:
        last_user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        return TurnAnalysis(corrections=_demo_corrections(last_user), word_usage=[])
    if schema is WritingFeedback:
        return _demo_writing_feedback(messages)
    if schema is PageGlossary:
        content = next((m.content for m in reversed(messages) if m.role == "user"), "")
        first_line = content.partition("\n")[0]
        forms = [f.strip() for f in first_line.removeprefix("Words:").split(",") if f.strip()]
        return PageGlossary(
            entries=[
                GlossEntry(form=f, lemma=f, pos="palavra", meaning_pt=f"{f} (demonstração)")
                for f in forms
            ]
        )
    if schema is ReportFeedback:
        interview = (
            InterviewAssessment(
                clarity="Suas respostas foram claras e fáceis de acompanhar.",
                structure="Organize cada resposta em contexto, ação e resultado.",
                vocabulary="O vocabulário foi adequado; tente variar os conectivos.",
            )
            if messages and INTERVIEW_MARKER in messages[0].content
            else None
        )
        return ReportFeedback(
            improvements=[
                "Revise os tempos verbais nas frases mais longas.",
                "Tente usar mais palavras-alvo em frases completas.",
            ],
            interview=interview,
        )
    raise LLMError(f"demo_responder has no answer for {schema.__name__}")
