from pathlib import Path

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from parlo.scenarios.loader import WordRange, load_scenarios

REAL_YAML = Path(__file__).resolve().parents[1] / "scenarios.yaml"

ENTRY = """
- id: {id}
  title: T
  description: D
  type: practice
  categories: [{category}]
  levels: [beginner]
  tutor_role: You are a tutor.
  writing_task:
    genre: message
    instruction: Escreva uma mensagem.
    words: {{beginner: [40, 80]}}
"""


def test_loads_all_scenarios() -> None:
    scenarios = load_scenarios(REAL_YAML)

    assert set(scenarios) == {
        "tech-interview",
        "behavioral-interview",
        "work-meeting",
        "travel",
        "small-talk",
        "doctor-visit",
    }
    assert scenarios["tech-interview"].type == "interview"
    assert scenarios["travel"].categories == ["Travel", "Transport", "Food"]
    for scenario in scenarios.values():
        assert scenario.levels == ["beginner", "intermediate", "advanced"]


def test_rejects_duplicate_ids(tmp_path: Path) -> None:
    path = tmp_path / "s.yaml"
    path.write_text(
        ENTRY.format(id="a", category="Work") + ENTRY.format(id="a", category="Work"),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate"):
        load_scenarios(path)


def test_rejects_unknown_category(tmp_path: Path) -> None:
    path = tmp_path / "s.yaml"
    path.write_text(ENTRY.format(id="a", category="Nope"), encoding="utf-8")

    with pytest.raises(ValueError, match="Nope"):
        load_scenarios(path, known_categories={"Work"})
    assert "a" in load_scenarios(path, known_categories=None)


def test_every_scenario_has_writing_task() -> None:
    for scenario in load_scenarios(REAL_YAML).values():
        task = scenario.writing_task
        assert task.instruction.strip()
        assert set(task.words) == set(scenario.levels)
    tech = load_scenarios(REAL_YAML)["tech-interview"].writing_task
    assert tech.genre == "answer"
    assert (tech.words["advanced"].min, tech.words["advanced"].max) == (120, 200)


def test_writing_task_missing_level_rejected(tmp_path: Path) -> None:
    path = tmp_path / "s.yaml"
    path.write_text(
        ENTRY.format(id="a", category="Work").replace(
            "levels: [beginner]", "levels: [beginner, intermediate]"
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="a"):
        load_scenarios(path)


def test_word_range_requires_min_below_max() -> None:
    assert WordRange(min=40, max=80).max == 80
    for bad in [(0, 10), (80, 80), (90, 80)]:
        with pytest.raises(ValidationError):
            WordRange(min=bad[0], max=bad[1])


async def test_list_route_hides_tutor_role(client: AsyncClient) -> None:
    response = await client.get("/api/scenarios")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 6
    for item in body:
        assert set(item) == {"id", "title", "description", "type", "levels"}
