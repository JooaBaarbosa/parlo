import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.auth.models import Visitor
from parlo.auth.tokens import COOKIE_NAME, load_token
from parlo.config import Settings
from parlo.db import get_db
from parlo.sessions.models import OwnerKind


@dataclass(frozen=True)
class Actor:
    kind: OwnerKind
    visitor_id: uuid.UUID | None = None


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def client_ip(request: Request, settings: Settings) -> str:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first
    return request.client.host if request.client else "unknown"


def _unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Nao autenticado")


async def get_actor(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> Actor:
    token = request.cookies.get(COOKIE_NAME)
    payload = load_token(settings.secret_key, token) if token else None
    if payload is None:
        raise _unauthorized()
    if payload["kind"] == "owner":
        return Actor(kind="owner")
    try:
        visitor_id = uuid.UUID(str(payload.get("visitor_id")))
    except ValueError:
        raise _unauthorized() from None
    if await db.get(Visitor, visitor_id) is None:
        raise _unauthorized()
    return Actor(kind="visitor", visitor_id=visitor_id)


def require_owner(actor: Annotated[Actor, Depends(get_actor)]) -> Actor:
    if actor.kind != "owner":
        raise _unauthorized()
    return actor
