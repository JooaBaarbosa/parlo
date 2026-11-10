import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from parlo.scenarios.loader import Level

TURN_MAX_CHARS = 2000


class CreateSessionIn(BaseModel):
    scenario_id: str
    level: Level


class TurnIn(BaseModel):
    text: str = Field(max_length=TURN_MAX_CHARS)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("text must not be blank")
        return value


class ScenarioRef(BaseModel):
    id: str
    title: str
    type: Literal["practice", "interview"]


class TargetWordOut(BaseModel):
    id: int
    word: str
    ipa: str
    definition: str


class SessionOut(BaseModel):
    id: uuid.UUID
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


class SessionSummaryOut(BaseModel):
    id: uuid.UUID
    scenario_title: str
    level: Level
    status: str
    created_at: datetime
