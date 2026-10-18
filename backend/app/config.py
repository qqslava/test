from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings are read from environment variables (.env)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "shop"
    app_env: str = "dev"  # dev | test | prod

    database_url: str
    redis_url: str


@lru_cache
def get_settings() -> Settings:
    return Settings()
