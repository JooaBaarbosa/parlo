import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from parlo.db import Base

ItemKind = Literal["sentence", "task"]
AttemptStatus = Literal["pending", "ok", "failed"]

# A pending attempt older than this is treated as failed (its worker is presumed dead).
PENDING_STALE_AFTER = timedelta(minutes=2)


class WritingItem(Base):
    __tablename__ = "writing_items"
    __table_args__ = (UniqueConstraint("session_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessions.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    word_id: Mapped[int | None] = mapped_column(ForeignKey("words.id"), nullable=True)

    attempts: Mapped[list[WritingAttempt]] = relationship(
        order_by="WritingAttempt.attempt", cascade="all, delete-orphan", passive_deletes=True
    )


class WritingAttempt(Base):
    __tablename__ = "writing_attempts"
    __table_args__ = (
        UniqueConstraint("item_id", "attempt"),
        CheckConstraint("attempt IN (1, 2)", name="ck_writing_attempts_attempt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("writing_items.id", ondelete="CASCADE"))
    attempt: Mapped[int] = mapped_column(SmallInteger)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    feedback: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
