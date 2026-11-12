"""The curated list of books in `readings.yaml`."""

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from parlo.scenarios.loader import Level


class BookEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    gutenberg_id: int
    title: str
    author: str
    level: Level
    section_pattern: str
    max_sections: int = Field(gt=0)

    @field_validator("section_pattern")
    @classmethod
    def _check_pattern(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"invalid section_pattern: {exc}") from exc
        return value


def load_catalog(path: Path) -> list[BookEntry]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    entries: list[BookEntry] = []
    seen: set[str] = set()
    for item in raw:
        entry = BookEntry.model_validate(item)
        if entry.id in seen:
            raise ValueError(f"duplicate book id: {entry.id}")
        seen.add(entry.id)
        entries.append(entry)
    return entries
