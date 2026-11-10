from pathlib import Path

import pytest
from httpx import AsyncClient

from parlo.scenarios.loader import load_scenarios

REAL_YAML = Path(__file__).resolve().parents[1] / "scenarios.yaml"

ENTRY = """
- id: {id}
  title: T
  description: D
  type: practice
  categories: [{category}]
  levels: [beginner]
  tutor_role: You are a tutor.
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


async def test_list_route_hides_tutor_role(client: AsyncClient) -> None:
    response = await client.get("/api/scenarios")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 6
    for item in body:
        assert set(item) == {"id", "title", "description", "type", "levels"}
