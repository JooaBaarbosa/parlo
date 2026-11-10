from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

Level = Literal["beginner", "intermediate", "advanced"]


class Scenario(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    description: str
    type: Literal["practice", "interview"]
    categories: list[str]
    levels: list[Level]
    tutor_role: str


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
        scenarios[scenario.id] = scenario
    return scenarios
