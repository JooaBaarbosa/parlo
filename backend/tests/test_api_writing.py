# ruff: noqa: F811  (fixtures imported from sibling test modules)
import asyncio
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo.app import create_app
from parlo.auth.passwords import hash_password
from parlo.config import Settings
from parlo.llm.base import LLMError
from parlo.sessions import repository as sessions_repo
from parlo.sessions.models import LLMUsage
from parlo.writing import repository as repo
from parlo.writing.models import PENDING_STALE_AFTER, WritingAttempt
from test_api_sessions import (  # noqa: F401
    PASSWORD,
    Env,
    GatedLLM,
    env,
    llm,
    new_session,
    owner,
    visitor,
    word_example,
    words,
)

pytestmark = pytest.mark.usefixtures("words")


def _attempts_url(sid: str, position: int) -> str:
    return f"/api/sessions/{sid}/items/{position}/attempts"


async def _attempt(c: AsyncClient, sid: str, position: int, text: str) -> Response:
    return await c.post(_attempts_url(sid, position), json={"text": text})


async def _retry(c: AsyncClient, sid: str, position: int) -> Response:
    return await c.post(_attempts_url(sid, position) + "/retry")


async def _item(c: AsyncClient, sid: str, position: int) -> dict[str, Any]:
    detail = (await c.get(f"/api/sessions/{sid}")).json()
    item: dict[str, Any] = detail["items"][position]
    return item


async def _word(c: AsyncClient, sid: str, position: int) -> str:
    return str((await _item(c, sid, position))["word"]["word"])


def _code(r: Response) -> object:
    return r.json()["detail"]["code"]


async def test_create_writing_session_returns_kind_and_seven_items(env: Env) -> None:
    c = await owner(env)

    created = await c.post(
        "/api/sessions", json={"scenario_id": "travel", "level": "beginner", "kind": "writing"}
    )
    sid = created.json()["id"]
    detail = (await c.get(f"/api/sessions/{sid}")).json()
    listing = (await c.get("/api/sessions")).json()

    assert created.status_code == 201
    assert created.json()["kind"] == "writing"
    assert detail["kind"] == "writing"
    assert detail["messages"] == [] and detail["analyses"] == []
    items = detail["items"]
    assert [(i["position"], i["kind"]) for i in items] == [(p, "sentence") for p in range(6)] + [
        (6, "task")
    ]
    target_ids = [w["id"] for w in detail["target_words"]]
    assert sorted(i["word"]["id"] for i in items[:6]) == sorted(target_ids)
    for item in items[:6]:
        word = item["word"]
        assert set(word) == {"id", "word", "ipa", "definition", "example"}
        assert word["example"] == word_example(word["word"])
    assert items[6]["word"] is None
    assert all(i["attempts"] == [] for i in items)
    task = env.scenarios["travel"].writing_task
    assert detail["writing_task"] == {
        "genre": task.genre,
        "instruction": task.instruction,
        "min_words": task.words["beginner"].min,
        "max_words": task.words["beginner"].max,
    }
    assert [s["kind"] for s in listing] == ["writing"]


async def test_first_and_second_attempt(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    word = await _word(c, sid, 0)

    first = await _attempt(c, sid, 0, "  I is ready  ")
    second = await _attempt(c, sid, 0, f"I am ready with my {word}.")

    assert first.status_code == 201
    body = first.json()
    assert body["attempt"] == 1
    assert body["text"] == "I is ready"
    assert body["status"] == "ok"
    feedback = body["feedback"]
    assert feedback["verdict"] == "needs_work"
    assert feedback["corrections"][0]["suggestion"] == "I am"
    assert feedback["word_usage"] == [{"word": word, "status": "not_used"}]
    assert set(feedback) == {"verdict", "corrections", "word_usage", "improved_version", "comment"}
    assert second.status_code == 201
    assert second.json()["attempt"] == 2
    assert second.json()["feedback"]["word_usage"] == [{"word": word, "status": "used_correctly"}]
    # Attempt 2 is corrected against attempt 1 and its feedback.
    assert "I is ready" in env.llm.calls[-1]["messages"][-1].content
    item = await _item(c, sid, 0)
    assert [a["attempt"] for a in item["attempts"]] == [1, 2]
    assert item["attempts"][0] == body


async def test_third_attempt_409_no_more_attempts(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    await _attempt(c, sid, 0, "One.")
    await _attempt(c, sid, 0, "Two.")
    calls = len(env.llm.calls)

    third = await _attempt(c, sid, 0, "Three.")

    assert third.status_code == 409
    assert _code(third) == "no_more_attempts"
    assert len(env.llm.calls) == calls


async def test_rewrite_after_failed_first_attempt_409_retry_required(env: Env) -> None:
    env.llm._structured = [LLMError("boom")]
    c = await owner(env)
    sid = await new_session(c, kind="writing")

    failed = await _attempt(c, sid, 0, "I is here.")
    rewrite = await _attempt(c, sid, 0, "I am here.")

    assert failed.status_code == 201
    assert failed.json()["status"] == "failed"
    assert failed.json()["feedback"] is None
    assert rewrite.status_code == 409
    assert _code(rewrite) == "retry_required"


async def test_rewrite_while_first_pending_409_attempt_in_progress(
    env: Env, db: AsyncSession
) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    item = await repo.get_item(db, uuid.UUID(sid), 0)
    assert item is not None
    await repo.insert_attempt(db, item.id, 1, "Still being corrected.")

    r = await _attempt(c, sid, 0, "Another text.")

    assert r.status_code == 409
    assert _code(r) == "attempt_in_progress"
    assert env.llm.calls == []


async def test_concurrent_duplicate_attempts_only_one_calls_llm(
    settings: Settings, engine: AsyncEngine
) -> None:
    gated = GatedLLM()
    app = create_app(
        settings.model_copy(update={"owner_password_hash": hash_password(PASSWORD)}), gated
    )
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            login = await c.post(
                "/api/auth/login", json={"username": "owner", "password": PASSWORD}
            )
            assert login.status_code == 204
            sid = await new_session(c, kind="writing")

            async def open_gate() -> None:
                await gated.started.wait()
                gated.gate.set()

            first, second, _ = await asyncio.wait_for(
                asyncio.gather(
                    _attempt(c, sid, 0, "Double click."),
                    _attempt(c, sid, 0, "Double click."),
                    open_gate(),
                ),
                10,
            )

    responses = sorted([first, second], key=lambda r: r.status_code)
    assert [r.status_code for r in responses] == [201, 409]
    assert _code(responses[1]) == "attempt_in_progress"
    assert len(gated.calls) == 1


async def test_retry_failed_attempt_then_ok(env: Env) -> None:
    env.llm._structured = [LLMError("boom")]
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    failed = await _attempt(c, sid, 0, "I is here.")

    retried = await _retry(c, sid, 0)

    assert failed.json()["status"] == "failed"
    assert retried.status_code == 200
    body = retried.json()
    assert body["attempt"] == 1
    assert body["text"] == "I is here."
    assert body["status"] == "ok"
    assert body["feedback"]["corrections"][0]["suggestion"] == "I am"
    # The retry does not use up the rewrite.
    assert (await _attempt(c, sid, 0, "I am here.")).json()["attempt"] == 2


async def test_retry_second_attempt_passes_first_as_previous(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    await _attempt(c, sid, 0, "I is first.")
    env.llm._structured = [LLMError("boom")]
    assert (await _attempt(c, sid, 0, "I am second.")).json()["status"] == "failed"

    retried = await _retry(c, sid, 0)

    assert retried.status_code == 200
    assert retried.json()["attempt"] == 2
    assert retried.json()["status"] == "ok"
    assert "I is first." in env.llm.calls[-1]["messages"][-1].content


async def test_retry_ok_attempt_409_nothing_to_retry(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    empty = await _retry(c, sid, 0)
    await _attempt(c, sid, 0, "Fine.")
    calls = len(env.llm.calls)

    ok = await _retry(c, sid, 0)

    assert empty.status_code == 409
    assert _code(empty) == "nothing_to_retry"
    assert ok.status_code == 409
    assert _code(ok) == "nothing_to_retry"
    assert len(env.llm.calls) == calls


async def test_stale_pending_shown_failed_and_retryable(env: Env, db: AsyncSession) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    item = await repo.get_item(db, uuid.UUID(sid), 0)
    assert item is not None
    attempt = await repo.insert_attempt(db, item.id, 1, "I is stuck.")
    assert attempt is not None
    stale = datetime.now(UTC) - PENDING_STALE_AFTER - PENDING_STALE_AFTER
    await db.execute(
        update(WritingAttempt).where(WritingAttempt.id == attempt.id).values(updated_at=stale)
    )
    await db.commit()

    shown = (await _item(c, sid, 0))["attempts"][0]
    rewrite = await _attempt(c, sid, 0, "I am new.")
    retried = await _retry(c, sid, 0)

    assert shown["status"] == "failed"
    assert shown["feedback"] is None
    assert rewrite.status_code == 409
    assert _code(rewrite) == "retry_required"
    assert retried.status_code == 200
    assert retried.json()["status"] == "ok"
    assert retried.json()["text"] == "I is stuck."


async def test_sentence_over_300_chars_422_text_too_long(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")

    long = await _attempt(c, sid, 0, "a" * 301)
    at_limit = await _attempt(c, sid, 1, "a" * 300)

    assert long.status_code == 422
    assert _code(long) == "text_too_long"
    assert (await _item(c, sid, 0))["attempts"] == []
    assert at_limit.status_code == 201


async def test_task_accepts_1500_chars_and_rejects_1501(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")

    rejected = await _attempt(c, sid, 6, "a" * 1501)
    accepted = await _attempt(c, sid, 6, "a" * 1500)

    assert rejected.status_code == 422
    assert accepted.status_code == 201
    assert accepted.json()["attempt"] == 1


async def test_blank_text_422(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")

    r = await _attempt(c, sid, 0, "   ")

    assert r.status_code == 422
    assert env.llm.calls == []


async def test_attempt_on_finished_session_409(env: Env, db: AsyncSession) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")
    await sessions_repo.finish_session(db, uuid.UUID(sid), {})

    attempt = await _attempt(c, sid, 0, "Hello.")
    retry = await _retry(c, sid, 0)

    assert attempt.status_code == 409
    assert _code(attempt) == "session_finished"
    assert retry.status_code == 409
    assert _code(retry) == "session_finished"
    assert env.llm.calls == []


async def test_attempt_on_conversation_session_409_wrong_session_kind(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c)

    attempt = await _attempt(c, sid, 0, "Hello.")
    retry = await _retry(c, sid, 0)

    assert attempt.status_code == 409
    assert _code(attempt) == "wrong_session_kind"
    assert retry.status_code == 409
    assert _code(retry) == "wrong_session_kind"


async def test_unknown_position_404_item_not_found(env: Env) -> None:
    c = await owner(env)
    sid = await new_session(c, kind="writing")

    attempt = await _attempt(c, sid, 7, "Hello.")
    retry = await _retry(c, sid, 7)

    assert attempt.status_code == 404
    assert _code(attempt) == "item_not_found"
    assert retry.status_code == 404
    assert _code(retry) == "item_not_found"


async def test_other_visitor_session_404(env: Env) -> None:
    a = await visitor(env)
    b = await visitor(env)
    sid = await new_session(a, kind="writing")

    attempt = await _attempt(b, sid, 0, "Hello.")
    retry = await _retry(b, sid, 0)
    unknown = await _attempt(a, str(uuid.uuid4()), 0, "Hello.")

    assert [attempt.status_code, retry.status_code, unknown.status_code] == [404, 404, 404]
    assert _code(attempt) == "session_not_found"
    assert env.llm.calls == []


async def test_visitor_can_have_one_session_per_kind(env: Env) -> None:
    c = await visitor(env)
    body = {"scenario_id": "travel", "level": "beginner"}

    conversation = await c.post("/api/sessions", json=body)
    writing = await c.post("/api/sessions", json={**body, "kind": "writing"})
    second_writing = await c.post("/api/sessions", json={**body, "kind": "writing"})
    second_conversation = await c.post("/api/sessions", json=body)

    assert conversation.status_code == 201
    assert writing.status_code == 201
    assert writing.json()["kind"] == "writing"
    assert second_writing.status_code == 409
    assert _code(second_writing) == "demo_session_used"
    assert second_conversation.status_code == 409


async def test_demo_budget_exhausted_mid_session_429_and_retry_still_refused(
    env: Env, db: AsyncSession
) -> None:
    c = await visitor(env)
    sid = await new_session(c, kind="writing")
    assert (await _attempt(c, sid, 0, "Before the cap.")).status_code == 201
    db.add(
        LLMUsage(
            owner_kind="visitor",
            model="claude-haiku-5-5",
            input_tokens=1,
            output_tokens=1,
            estimated_cost=Decimal("1000"),
        )
    )
    await db.commit()
    calls = len(env.llm.calls)

    refused = await _attempt(c, sid, 1, "After the cap.")
    saved = (await _item(c, sid, 1))["attempts"]
    retry = await _retry(c, sid, 1)

    assert refused.status_code == 429
    assert _code(refused) == "demo_budget_exhausted"
    assert [(a["attempt"], a["text"], a["status"]) for a in saved] == [
        (1, "After the cap.", "failed")
    ]
    assert retry.status_code == 429
    assert _code(retry) == "demo_budget_exhausted"
    assert (await _item(c, sid, 1))["attempts"][0]["status"] == "failed"
    assert len(env.llm.calls) == calls
