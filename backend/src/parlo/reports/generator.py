import uuid
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from parlo.llm.base import ChatMessage, LLMError
from parlo.reports.scoreboard import compute_scoreboard, group_corrections
from parlo.sessions import repository as repo
from parlo.sessions.models import Analysis, Message, SessionRow
from parlo.sessions.repository import WordStatus
from parlo.tutor.analysis import Correction
from parlo.tutor.engine import TutorDeps
from parlo.tutor.prompts import feedback_system

FEEDBACK_MAX_TOKENS = 1024
INTERVIEW_MARKER = "Scenario type: interview"


class InterviewAssessment(BaseModel):
    clarity: str
    structure: str
    vocabulary: str


class ReportFeedback(BaseModel):
    improvements: list[str] = Field(min_length=2, max_length=3)
    interview: InterviewAssessment | None


class ScoreboardEntry(BaseModel):
    word_id: int
    word: str
    ipa: str
    definition: str
    example: str
    status: WordStatus


class Report(BaseModel):
    kind: Literal["conversation"] = "conversation"
    session_id: uuid.UUID
    scenario: str
    scoreboard: list[ScoreboardEntry]
    corrections_by_kind: dict[str, list[Correction]]
    feedback: ReportFeedback | None
    unavailable_turns: int


def _summary(
    scenario_type: Literal["practice", "interview"],
    session: SessionRow,
    board: dict[int, WordStatus],
    corrections: dict[str, list[Correction]],
    messages: list[Message],
) -> str:
    lines = [f"Scenario type: {scenario_type}", f"Level: {session.level}", "", "Target words:"]
    lines += [f"- {w.word}: {board[w.id]}" for w in session.words]
    lines += ["", "Corrections found:"]
    found = [(kind, c) for kind, items in corrections.items() for c in items]
    lines += [f"- [{kind}] {c.original} -> {c.suggestion}" for kind, c in found] or ["- none"]
    if scenario_type == "interview":
        lines += ["", "Learner answers:"]
        lines += [f"- {m.content}" for m in messages if m.role == "user"]
    return "\n".join(lines)


async def _generate_feedback(
    deps: TutorDeps, session: SessionRow, summary: str, interview: bool
) -> ReportFeedback | None:
    visitor = session.owner_kind == "visitor"
    model = deps.settings.demo_model if visitor else deps.settings.owner_model
    try:
        meter = await deps.meter(
            session_id=session.id,
            owner_kind="visitor" if visitor else "owner",
            model=model,
            system=feedback_system(interview),
            messages=[ChatMessage(role="user", content=summary)],
            max_tokens=FEEDBACK_MAX_TOKENS,
        )
    except HTTPException:
        return None  # demo budget or session call cap reached: report without feedback
    try:
        feedback = await meter.structured(deps.llm, ReportFeedback)
    except LLMError:
        return None
    if not interview and feedback.interview is not None:
        feedback = feedback.model_copy(update={"interview": None})
    return feedback


def scoreboard_entries(session: SessionRow, board: dict[int, WordStatus]) -> list[ScoreboardEntry]:
    return [
        ScoreboardEntry(
            word_id=w.id,
            word=w.word,
            ipa=w.ipa,
            definition=w.definition,
            example=w.examples[0] if w.examples else "",
            status=board[w.id],
        )
        for w in session.words
    ]


def _build_report(
    deps: TutorDeps,
    session: SessionRow,
    analyses: list[Analysis],
    feedback: ReportFeedback | None,
) -> Report:
    ok = [a for a in analyses if a.status == "ok"]
    board = compute_scoreboard([w.id for w in session.words], [a.word_usage for a in ok])
    return Report(
        session_id=session.id,
        scenario=deps.scenarios[session.scenario_id].title,
        scoreboard=scoreboard_entries(session, board),
        corrections_by_kind=group_corrections([a.corrections for a in ok]),
        feedback=feedback,
        unavailable_turns=sum(1 for a in analyses if a.status == "unavailable"),
    )


def _saved_feedback(raw: dict[str, Any] | None) -> ReportFeedback | None:
    """Saved feedback, or None when generation had failed (stored as an `unavailable` marker)."""
    try:
        return ReportFeedback.model_validate(raw)
    except ValidationError:
        return None


async def finish_and_report(deps: TutorDeps, session_id: uuid.UUID) -> Report:
    """Finish the session once (row lock) and return its report; repeats reuse the saved one."""
    async with deps.session_factory() as db:
        # NO KEY UPDATE serializes finishers without blocking llm_usage FK inserts.
        await db.execute(
            select(SessionRow.id).where(SessionRow.id == session_id).with_for_update(key_share=True)
        )
        session = await repo.get_session(db, session_id)
        if session is None:
            raise LookupError(f"session {session_id} not found")
        analyses = await repo.list_analyses(db, session_id)
        if session.status == "finished":
            return _build_report(deps, session, analyses, _saved_feedback(session.report_feedback))

        scenario_type = deps.scenarios[session.scenario_id].type
        ok = [a for a in analyses if a.status == "ok"]
        board = compute_scoreboard([w.id for w in session.words], [a.word_usage for a in ok])
        summary = _summary(
            scenario_type,
            session,
            board,
            group_corrections([a.corrections for a in ok]),
            await repo.list_messages(db, session_id),
        )
        feedback = await _generate_feedback(deps, session, summary, scenario_type == "interview")
        saved = feedback.model_dump(mode="json") if feedback else {"unavailable": True}
        # One transaction, committed while the row lock is held: finished implies progress applied.
        await repo.finish_session(db, session_id, saved, commit=False)
        if session.owner_kind == "owner":
            await repo.apply_word_progress(db, board, commit=False)
        await db.commit()
        return _build_report(deps, session, analyses, feedback)
