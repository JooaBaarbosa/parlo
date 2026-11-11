import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select

from parlo.reports.generator import ScoreboardEntry, scoreboard_entries
from parlo.reports.scoreboard import compute_scoreboard, group_corrections
from parlo.sessions import repository as repo
from parlo.sessions.models import SessionRow
from parlo.tutor.analysis import Correction
from parlo.tutor.engine import TutorDeps
from parlo.writing import repository as writing_repo
from parlo.writing.schemas import AttemptOut, attempt_out


class WritingTaskResult(BaseModel):
    instruction: str
    attempts: list[AttemptOut]


class WritingReport(BaseModel):
    kind: Literal["writing"] = "writing"
    session_id: uuid.UUID
    scenario: str
    scoreboard: list[ScoreboardEntry]
    corrections_by_kind: dict[str, list[Correction]]
    task: WritingTaskResult
    items_without_feedback: int


async def finish_writing_and_report(deps: TutorDeps, session_id: uuid.UUID) -> WritingReport:
    """Finish the writing session once (row lock) and return its report; repeats rebuild it."""
    async with deps.session_factory() as db:
        # Same lock as finish_and_report: serializes finishers without blocking usage inserts.
        await db.execute(
            select(SessionRow.id).where(SessionRow.id == session_id).with_for_update(key_share=True)
        )
        session = await repo.get_session(db, session_id)
        if session is None:
            raise LookupError(f"session {session_id} not found")
        items = await writing_repo.list_items(db, session_id)
        ok_attempts = [
            a for item in items for a in item.attempts if a.status == "ok" and a.feedback
        ]
        # The scoreboard counts first attempts only (the second is a rewrite after feedback).
        board = compute_scoreboard(
            [w.id for w in session.words],
            [a.feedback["word_usage"] for a in ok_attempts if a.attempt == 1],  # type: ignore[index]
        )
        if session.status != "finished":
            # One transaction, committed under the row lock: finished implies progress applied.
            await repo.finish_session(db, session_id, {}, commit=False)
            if session.owner_kind == "owner":
                await repo.apply_word_progress(db, board, commit=False)
            await db.commit()

        scenario = deps.scenarios[session.scenario_id]
        names_by_id = {w.id: w.word for w in session.words}
        now = datetime.now(UTC)
        return WritingReport(
            session_id=session.id,
            scenario=scenario.title,
            scoreboard=scoreboard_entries(session, board),
            corrections_by_kind=group_corrections(
                [a.feedback["corrections"] for a in ok_attempts]  # type: ignore[index]
            ),
            task=WritingTaskResult(
                instruction=scenario.writing_task.instruction,
                attempts=[
                    attempt_out(a, now, names_by_id)
                    for item in items
                    if item.kind == "task"
                    for a in item.attempts
                ],
            ),
            items_without_feedback=sum(
                1 for item in items if not any(a.status == "ok" for a in item.attempts)
            ),
        )
