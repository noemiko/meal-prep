"""Application settings, read from the environment and an optional ``.env`` file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = "postgresql+psycopg://mealpilot:mealpilot@localhost:5432/mealpilot"
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    DATABASE_URL: str = DEFAULT_DATABASE_URL
    EMBEDDING_MODEL: str = DEFAULT_EMBEDDING_MODEL


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
