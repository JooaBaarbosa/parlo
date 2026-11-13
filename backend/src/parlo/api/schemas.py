import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from parlo.scenarios.loader import Genre, Level
from parlo.sessions.models import SessionKind
from parlo.writing.engine import TASK_MAX_CHARS
from parlo.writing.models import ItemKind
from parlo.writing.schemas import AttemptOut, WritingFeedbackOut

__all__ = ["AttemptOut", "WritingFeedbackOut"]

TURN_MAX_CHARS = 2000


def _strip_not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("text must not be blank")
    return value


class CreateSessionIn(BaseModel):
    scenario_id: str
    level: Level
    kind: SessionKind = "conversation"


class TurnIn(BaseModel):
    text: str = Field(max_length=TURN_MAX_CHARS)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        return _strip_not_blank(value)


class AttemptIn(BaseModel):
    text: str = Field(max_length=TASK_MAX_CHARS)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        return _strip_not_blank(value)


class ScenarioRef(BaseModel):
    id: str
    title: str
    type: Literal["practice", "interview"]


class TargetWordOut(BaseModel):
    id: int
    word: str
    ipa: str
    definition: str


class WritingWordOut(TargetWordOut):
    example: str


class WritingItemOut(BaseModel):
    position: int
    kind: ItemKind
    word: WritingWordOut | None
    attempts: list[AttemptOut]


class WritingTaskOut(BaseModel):
    genre: Genre
    instruction: str
    min_words: int
    max_words: int


class SessionOut(BaseModel):
    id: uuid.UUID
    kind: SessionKind
    scenario: ScenarioRef
    level: Level
    status: str
    target_words: list[TargetWordOut]
    turn_limit: int


class MessageOut(BaseModel):
    id: int
    role: str
    content: str


class AnalysisOut(BaseModel):
    message_id: int
    status: str
    corrections: list[dict[str, Any]]
    word_usage: list[dict[str, Any]]


class SessionDetailOut(SessionOut):
    messages: list[MessageOut]
    analyses: list[AnalysisOut]
    items: list[WritingItemOut]
    writing_task: WritingTaskOut | None


class SessionSummaryOut(BaseModel):
    id: uuid.UUID
    kind: SessionKind
    scenario_title: str
    level: Level
    status: str
    created_at: datetime


class BookOut(BaseModel):
    id: str
    title: str
    author: str
    level: Level
    gutenberg_id: int
    pages: int


class GlossWordOut(BaseModel):
    ipa: str
    level: Level
    definition: str


class GlossOut(BaseModel):
    lemma: str
    pos: str
    meaning_pt: str
    word: GlossWordOut | None


class PageOut(BaseModel):
    book: BookOut
    page: int
    total_pages: int
    section_title: str
    paragraphs: list[str]
    glossary: dict[str, GlossOut]
    source_url: str
