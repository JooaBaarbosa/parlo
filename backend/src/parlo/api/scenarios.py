from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from parlo.scenarios.loader import Level

router = APIRouter()


class ScenarioOut(BaseModel):
    id: str
    title: str
    description: str
    type: Literal["practice", "interview"]
    levels: list[Level]


@router.get("/api/scenarios")
async def list_scenarios(request: Request) -> list[ScenarioOut]:
    return [
        ScenarioOut(id=s.id, title=s.title, description=s.description, type=s.type, levels=s.levels)
        for s in request.app.state.scenarios.values()
    ]
