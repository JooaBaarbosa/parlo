from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from parlo.tutor.analysis import Correction, WordUsage
from parlo.writing.models import AttemptStatus, WritingAttempt
from parlo.writing.repository import effective_status


class WritingFeedbackOut(BaseModel):
    verdict: Literal["correct", "needs_work"]
    corrections: list[Correction]
    word_usage: list[WordUsage]
    improved_version: str
    comment: str


class AttemptOut(BaseModel):
    attempt: int
    text: str
    status: AttemptStatus
    feedback: WritingFeedbackOut | None


def feedback_out(stored: dict[str, Any], names_by_id: dict[int, str]) -> WritingFeedbackOut:
    """Stored feedback keeps word ids in word_usage; the API shows the words themselves."""
    return WritingFeedbackOut(
        verdict=stored["verdict"],
        corrections=[Correction.model_validate(c) for c in stored["corrections"]],
        word_usage=[
            WordUsage(word=names_by_id[u["word_id"]], status=u["status"])
            for u in stored["word_usage"]
            if u["word_id"] in names_by_id
        ],
        improved_version=stored["improved_version"],
        comment=stored["comment"],
    )


def attempt_out(attempt: WritingAttempt, now: datetime, names_by_id: dict[int, str]) -> AttemptOut:
    return AttemptOut(
        attempt=attempt.attempt,
        text=attempt.text,
        status=effective_status(attempt, now),
        feedback=(
            feedback_out(attempt.feedback, names_by_id) if attempt.feedback is not None else None
        ),
    )
