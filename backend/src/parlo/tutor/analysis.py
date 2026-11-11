from typing import Any, Literal, Protocol

from pydantic import BaseModel

from parlo.sessions.repository import WordStatus


class Correction(BaseModel):
    original: str
    suggestion: str
    kind: Literal["grammar", "vocab", "naturalness"]
    explanation: str


class WordUsage(BaseModel):
    word: str
    status: WordStatus


class TurnAnalysis(BaseModel):
    corrections: list[Correction]
    word_usage: list[WordUsage]


class HasWordUsage(Protocol):
    @property
    def word_usage(self) -> list[WordUsage]: ...


def _key(word: str) -> str:
    return word.strip().lower()


def normalize_word_usage(analysis: HasWordUsage, targets: dict[str, int]) -> list[dict[str, Any]]:
    """One entry per target word: unknown words are dropped, missing targets become not_used."""
    reported: dict[str, WordStatus] = {}
    for usage in analysis.word_usage:
        key = _key(usage.word)
        if key in targets:
            reported.setdefault(key, usage.status)
    return [
        {"word_id": word_id, "status": reported.get(_key(word), "not_used")}
        for word, word_id in targets.items()
    ]
