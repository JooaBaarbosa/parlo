from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from parlo.api import auth as auth_api
from parlo.api import scenarios as scenarios_api
from parlo.config import Settings, get_settings
from parlo.db import make_engine, make_session_factory
from parlo.llm.base import LLMClient
from parlo.llm.factory import make_llm
from parlo.scenarios.loader import load_scenarios


def create_app(settings: Settings | None = None, llm: LLMClient | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        app.state.engine = engine
        app.state.session_factory = make_session_factory(engine)
        app.state.scenarios = load_scenarios(settings.scenarios_path, known_categories=None)
        try:
            yield
        finally:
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

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
