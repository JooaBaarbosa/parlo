from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelPrice(BaseModel):
    """USD per million tokens."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PARLO_",
        env_file=".env",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = "postgresql+asyncpg://parlo:parlo@localhost:5432/parlo"
    anthropic_api_key: str = Field(default="", validation_alias="ANTHROPIC_API_KEY")
    llm_provider: Literal["anthropic", "fake"] = "anthropic"
    owner_model: str = "claude-sonnet-5-5"
    demo_model: str = "claude-haiku-5-5"
    model_prices: dict[str, ModelPrice] = Field(default_factory=dict)
    owner_username: str = "owner"
    owner_password_hash: str = ""
    secret_key: str = "change-me"
    demo_daily_budget_usd: Decimal = Decimal("1.00")
    trust_proxy: bool = False
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    cookie_secure: bool = False
    run_background_jobs: bool = True
    scenarios_path: Path = Path(__file__).resolve().parents[2] / "scenarios.yaml"
    readings_path: Path = Path(__file__).resolve().parents[2] / "readings.yaml"
    gloss_model: str = "claude-haiku-5-5"


@lru_cache
def get_settings() -> Settings:
    return Settings()
