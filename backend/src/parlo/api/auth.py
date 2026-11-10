import asyncio
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.auth.actors import Actor, client_ip, get_actor, get_settings_dep
from parlo.auth.demo import ensure_demo_budget, ensure_ip_not_rate_limited
from parlo.auth.login_limit import ensure_login_not_rate_limited, record_login_failure
from parlo.auth.models import Visitor
from parlo.auth.passwords import verify_against_dummy, verify_password
from parlo.auth.tokens import (
    COOKIE_NAME,
    make_owner_token,
    make_visitor_token,
    max_age_for,
)
from parlo.config import Settings
from parlo.db import get_db

router = APIRouter()

SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


class LoginIn(BaseModel):
    username: str
    password: str


class MeOut(BaseModel):
    kind: str


def _set_cookie(response: Response, settings: Settings, token: str, kind: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=max_age_for(kind),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post("/api/auth/login", status_code=204)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: SettingsDep,
) -> None:
    ip = client_ip(request, settings)
    await ensure_login_not_rate_limited(db, ip)
    username_ok = body.username == settings.owner_username
    # Always run one argon2 verification so a wrong username costs the same as a wrong password.
    if username_ok and settings.owner_password_hash:
        password_ok = await asyncio.to_thread(
            verify_password, body.password, settings.owner_password_hash
        )
    else:
        password_ok = await asyncio.to_thread(verify_against_dummy, body.password)
    if not (username_ok and password_ok):
        await record_login_failure(db, ip)
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos")
    _set_cookie(response, settings, make_owner_token(settings.secret_key), "owner")


@router.post("/api/auth/logout", status_code=204)
async def logout(response: Response, settings: SettingsDep) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.get("/api/auth/me")
async def me(actor: Annotated[Actor, Depends(get_actor)]) -> MeOut:
    return MeOut(kind=actor.kind)


@router.post("/api/demo/start", status_code=201)
async def demo_start(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: SettingsDep,
) -> MeOut:
    ip = client_ip(request, settings)
    await ensure_ip_not_rate_limited(db, ip)
    await ensure_demo_budget(db, settings)
    visitor = Visitor(id=uuid.uuid4(), ip=ip)
    db.add(visitor)
    await db.commit()
    _set_cookie(response, settings, make_visitor_token(settings.secret_key, visitor.id), "visitor")
    return MeOut(kind="visitor")
