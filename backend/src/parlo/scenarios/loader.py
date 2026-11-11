from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

Level = Literal["beginner", "intermediate", "advanced"]
Genre = Literal["email", "message", "answer", "paragraph"]


class WordRange(BaseModel):
    min: int
    max: int

    @model_validator(mode="after")
    def _check_order(self) -> WordRange:
        if not 0 < self.min < self.max:
            raise ValueError("word range requires 0 < min < max")
        return self


class WritingTask(BaseModel):
    model_config = ConfigDict(frozen=True)

    genre: Genre
    instruction: str
    words: dict[Level, WordRange]

    @field_validator("words", mode="before")
    @classmethod
    def _parse_ranges(cls, value: object) -> object:
        if isinstance(value, dict):
            return {
                level: {"min": rng[0], "max": rng[1]}
                if isinstance(rng, list | tuple) and len(rng) == 2
                else rng
                for level, rng in value.items()
            }
        return value


class Scenario(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    description: str
    type: Literal["practice", "interview"]
    categories: list[str]
    levels: list[Level]
    tutor_role: str
    writing_task: WritingTask


def load_scenarios(path: Path, known_categories: set[str] | None = None) -> dict[str, Scenario]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    scenarios: dict[str, Scenario] = {}
    for item in raw:
        scenario = Scenario.model_validate(item)
        if scenario.id in scenarios:
            raise ValueError(f"duplicate scenario id: {scenario.id}")
        if known_categories is not None:
            unknown = [c for c in scenario.categories if c not in known_categories]
            if unknown:
                raise ValueError(
                    f"scenario {scenario.id} has unknown categories: {', '.join(unknown)}"
                )
        missing = [lv for lv in scenario.levels if lv not in scenario.writing_task.words]
        if missing:
            raise ValueError(
                f"scenario {scenario.id} writing_task lacks word range for: {', '.join(missing)}"
            )
        scenarios[scenario.id] = scenario
    return scenarios
