from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from parlo.api import auth as auth_api
from parlo.api import scenarios as scenarios_api
from parlo.api import sessions as sessions_api
from parlo.config import Settings, get_settings
from parlo.db import make_engine, make_session_factory
from parlo.llm.base import LLMClient
from parlo.llm.factory import make_llm
from parlo.scenarios.loader import load_scenarios
from parlo.tutor.engine import TutorDeps


def validate_settings(settings: Settings) -> None:
    weak = settings.secret_key == "change-me" or len(settings.secret_key) < 32
    if weak and (settings.cookie_secure or settings.llm_provider == "anthropic"):
        raise ValueError("PARLO_SECRET_KEY must be set to a random value of at least 32 characters")


def create_app(settings: Settings | None = None, llm: LLMClient | None = None) -> FastAPI:
    settings = settings or get_settings()
    validate_settings(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        app.state.engine = engine
        app.state.session_factory = make_session_factory(engine)
        app.state.scenarios = load_scenarios(settings.scenarios_path, known_categories=None)
        deps = TutorDeps(
            llm=app.state.llm,
            session_factory=app.state.session_factory,
            settings=settings,
            scenarios=app.state.scenarios,
        )
        app.state.tutor_deps = deps
        try:
            yield
        finally:
            await deps.drain()
            await engine.dispose()

    app = FastAPI(title="Parlo", lifespan=lifespan)
    app.state.settings = settings
    app.state.llm = llm or make_llm(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_api.router)
    app.include_router(scenarios_api.router)
    app.include_router(sessions_api.router)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
