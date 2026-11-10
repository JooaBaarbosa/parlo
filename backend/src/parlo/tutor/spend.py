"""Metering of LLM calls: pessimistic reservations for visitors, plain recording for the owner."""

import math
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from parlo.auth.demo import ensure_demo_budget
from parlo.config import Settings
from parlo.llm.base import (
    ChatMessage,
    LLMClient,
    LLMInvalidOutput,
    StreamDone,
    SystemPrompt,
    TextDelta,
    Usage,
)
from parlo.llm.pricing import estimate_cost
from parlo.sessions import repository as repo
from parlo.sessions.models import LLMUsage, OwnerKind

DEMO_MAX_LLM_CALLS_PER_SESSION = 40
CHARS_PER_TOKEN_ESTIMATE = 3

# Serializes visitor reservations so the budget/cap check and the insert are atomic.
_RESERVATION_LOCK_SQL = text("SELECT pg_advisory_xact_lock(hashtext('parlo:demo_spend'))")


def estimate_input_tokens(system: SystemPrompt, messages: list[ChatMessage]) -> int:
    chars = len(system.stable) + len(system.volatile) + sum(len(m.content) for m in messages)
    return math.ceil(chars / CHARS_PER_TOKEN_ESTIMATE)


async def _ensure_session_call_cap(db: AsyncSession, session_id: uuid.UUID) -> None:
    count = (
        await db.execute(
            select(func.count()).select_from(LLMUsage).where(LLMUsage.session_id == session_id)
        )
    ).scalar_one()
    if count >= DEMO_MAX_LLM_CALLS_PER_SESSION:
        raise HTTPException(status_code=429, detail={"code": "demo_session_limit"})


@dataclass(frozen=True)
class CallMeter:
    """One LLM call and its spend record. `reservation_id` is set for visitor calls, whose
    worst-case cost is already counted before the call starts."""

    session_factory: async_sessionmaker[AsyncSession]
    settings: Settings
    session_id: uuid.UUID
    owner_kind: OwnerKind
    model: str
    system: SystemPrompt
    messages: list[ChatMessage]
    max_tokens: int
    reservation_id: int | None

    def stream_text(self, llm: LLMClient) -> AsyncIterator[TextDelta | StreamDone]:
        """Start the metered stream; the caller records the StreamDone usage."""
        return llm.stream_text(
            model=self.model, system=self.system, messages=self.messages, max_tokens=self.max_tokens
        )

    async def structured[T: BaseModel](self, llm: LLMClient, schema: type[T]) -> T:
        """Make the metered structured call and record its actual usage (also when the output
        is invalid but the provider reported the billed tokens)."""
        try:
            result, usage = await llm.structured(
                model=self.model,
                system=self.system,
                messages=self.messages,
                schema=schema,
                max_tokens=self.max_tokens,
            )
        except LLMInvalidOutput as exc:
            if exc.usage is not None:
                await self.record(exc.usage)
            raise
        await self.record(usage)
        return result

    async def record(self, usage: Usage) -> None:
        """Store the actual usage: settles the visitor reservation, or inserts the owner row."""
        cost = estimate_cost(usage, self.settings.model_prices)
        async with self.session_factory() as db:
            if self.reservation_id is None:
                await repo.record_usage(
                    db,
                    session_id=self.session_id,
                    owner_kind=self.owner_kind,
                    usage=usage,
                    cost=cost,
                )
            else:
                await repo.settle_usage(db, self.reservation_id, usage=usage, cost=cost)


async def open_meter(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    session_id: uuid.UUID,
    owner_kind: OwnerKind,
    model: str,
    system: SystemPrompt,
    messages: list[ChatMessage],
    max_tokens: int,
) -> CallMeter:
    """Call immediately before an LLM call. For visitors, checks the daily budget and the
    per-session call cap (HTTPException 429) and commits a worst-case reservation that stays
    counted if the call is aborted or fails."""
    reservation_id: int | None = None
    if owner_kind == "visitor":
        worst_case = Usage(
            model=model,
            input_tokens=estimate_input_tokens(system, messages),
            output_tokens=max_tokens,
        )
        cost = estimate_cost(worst_case, settings.model_prices)
        async with session_factory() as db:
            await db.execute(_RESERVATION_LOCK_SQL)
            await ensure_demo_budget(db, settings)
            await _ensure_session_call_cap(db, session_id)
            reservation_id = await repo.record_usage(
                db, session_id=session_id, owner_kind=owner_kind, usage=worst_case, cost=cost
            )
    return CallMeter(
        session_factory,
        settings,
        session_id,
        owner_kind,
        model,
        system,
        messages,
        max_tokens,
        reservation_id,
    )
