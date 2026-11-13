import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from parlo.api import auth as auth_api
from parlo.api import readings as readings_api
from parlo.api import scenarios as scenarios_api
from parlo.api import sessions as sessions_api
from parlo.api import writing as writing_api
from parlo.config import Settings, get_settings
from parlo.db import make_engine, make_session_factory
from parlo.jobs.cleanup import purge_expired_visitors, purge_old_login_failures
from parlo.llm.base import LLMClient
from parlo.llm.factory import make_llm
from parlo.scenarios.loader import load_scenarios
from parlo.tutor.engine import TutorDeps

logger = logging.getLogger(__name__)

CLEANUP_INTERVAL_SECONDS = 3600


async def _cleanup_loop(session_factory: async_sessionmaker[AsyncSession]) -> None:
    while True:
        try:
            async with session_factory() as db:
                now = datetime.now(UTC)
                await purge_expired_visitors(db, now)
                await purge_old_login_failures(db, now)
        except Exception:
            logger.exception("visitor cleanup failed")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)


def validate_settings(settings: Settings) -> None:
    weak = settings.secret_key == "change-me" or len(settings.secret_key) < 32
    if weak and (settings.cookie_secure or settings.llm_provider == "anthropic"):
        raise ValueError("PARLO_SECRET_KEY must be set to a random value of at least 32 characters")
    # Every LLM call is priced (demo budget), so both models need an entry in the price table.
    for model in (settings.owner_model, settings.demo_model):
        price = settings.model_prices.get(model)
        if price is None:
            raise ValueError(f"PARLO_MODEL_PRICES has no entry for model {model!r}")
        if settings.llm_provider == "anthropic" and (price.input <= 0 or price.output <= 0):
            raise ValueError(f"PARLO_MODEL_PRICES must have positive prices for {model!r}")
    if settings.llm_provider == "anthropic" and not settings.anthropic_api_key:
        raise ValueError("ANTHROPIC_API_KEY must be set when PARLO_LLM_PROVIDER is anthropic")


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
        cleanup_task = (
            asyncio.create_task(_cleanup_loop(app.state.session_factory))
            if settings.run_background_jobs
            else None
        )
        try:
            yield
        finally:
            if cleanup_task is not None:
                cleanup_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await cleanup_task
            await deps.drain()
            await app.state.llm.aclose()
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
    app.include_router(writing_api.router)
    app.include_router(readings_api.router)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
