import asyncio
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel

from parlo.llm.base import LLMError, LLMInvalidOutput
from parlo.sessions.models import SessionRow
from parlo.tutor.analysis import Correction, WordUsage, normalize_word_usage
from parlo.tutor.engine import TutorDeps
from parlo.writing import repository as repo
from parlo.writing.models import WritingAttempt, WritingItem
from parlo.writing.prompts import writing_messages, writing_system

WRITING_FEEDBACK_MAX_TOKENS = 1024
SENTENCE_MAX_CHARS = 300
TASK_MAX_CHARS = 1500
# Total time for the LLM calls of one evaluation; kept below PENDING_STALE_AFTER (2 min).
EVALUATION_TIMEOUT_SECONDS = 100


class WritingFeedback(BaseModel):
    verdict: Literal["correct", "needs_work"]
    corrections: list[Correction]
    word_usage: list[WordUsage]
    improved_version: str
    comment: str


async def evaluate_attempt(
    deps: TutorDeps,
    session: SessionRow,
    item: WritingItem,
    attempt: WritingAttempt,
    previous: WritingAttempt | None,
) -> WritingAttempt:
    """Correct one attempt and persist the result: `ok` with the feedback, or `failed`.

    Raises HTTPException (429) when a visitor call is refused, after marking the attempt failed.
    """
    visitor = session.owner_kind == "visitor"
    model = deps.settings.demo_model if visitor else deps.settings.owner_model
    scenario = deps.scenarios[session.scenario_id]
    words = [w for w in session.words if item.kind == "task" or w.id == item.word_id]
    targets = {w.word.strip().lower(): w.id for w in words}
    names_by_id = {w.id: w.word for w in session.words}

    previous_pair: tuple[str, WritingFeedback] | None = None
    if previous is not None and previous.status == "ok" and previous.feedback is not None:
        previous_pair = (previous.text, _stored_feedback(previous.feedback, names_by_id))

    system = writing_system(scenario, session.level, item.kind)  # type: ignore[arg-type]
    messages = writing_messages([w.word for w in words], attempt.text, previous_pair)

    feedback: WritingFeedback | None = None
    refused: HTTPException | None = None
    try:
        async with asyncio.timeout(EVALUATION_TIMEOUT_SECONDS):
            for _ in range(2):
                try:
                    meter = await deps.meter(
                        session_id=session.id,
                        owner_kind="visitor" if visitor else "owner",
                        model=model,
                        system=system,
                        messages=messages,
                        max_tokens=WRITING_FEEDBACK_MAX_TOKENS,
                    )
                    feedback = await meter.structured(deps.llm, WritingFeedback)
                except LLMInvalidOutput:
                    continue
                except LLMError:
                    break
                except HTTPException as exc:  # demo budget or session call cap reached
                    refused = exc
                    break
                break
    except TimeoutError:  # treated like an LLMError: the attempt is marked failed
        feedback = None

    stored: dict[str, Any] | None = None
    if feedback is not None:
        stored = feedback.model_dump(mode="json")
        stored["word_usage"] = normalize_word_usage(feedback, targets)
    async with deps.session_factory() as db:
        await repo.complete_attempt(
            db, attempt.id, status="ok" if stored is not None else "failed", feedback=stored
        )
        updated = await db.get(WritingAttempt, attempt.id, populate_existing=True)
    if refused is not None:
        raise refused
    assert updated is not None
    return updated


def _stored_feedback(stored: dict[str, Any], names_by_id: dict[int, str]) -> WritingFeedback:
    """Rebuild a feedback from its stored form, where word_usage holds word ids."""
    return WritingFeedback(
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
