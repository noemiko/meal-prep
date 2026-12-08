"""Application settings, read from the environment and an optional ``.env`` file."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = "postgresql+psycopg://mealpilot:mealpilot@localhost:5432/mealpilot"
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
DEFAULT_PLAN_MODEL = "claude-opus-5-5"

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str = DEFAULT_DATABASE_URL
    EMBEDDING_MODEL: str = DEFAULT_EMBEDDING_MODEL
    # Plan generation. Without ANTHROPIC_API_KEY here (or in .env) the anthropic SDK
    # resolves credentials itself (an `ant auth login` profile, or the environment).
    # The SDK never reads .env, so a key kept there is passed through explicitly.
    ANTHROPIC_API_KEY: SecretStr | None = None
    PLAN_MODEL: str = DEFAULT_PLAN_MODEL
    PLAN_EFFORT: Effort = "low"
    PLAN_MAX_REPAIRS: int = Field(default=2, ge=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
