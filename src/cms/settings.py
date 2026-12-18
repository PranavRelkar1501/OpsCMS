"""Typed configuration, read once from the environment (and .env in development).

Secrets are SecretStr so they never appear in logs or reprs, and the app
refuses to start when one is missing or too weak: fail closed, not open.
"""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CMS_", extra="ignore")

    # postgresql+asyncpg://user:password@host:5432/dbname
    database_url: SecretStr
    # HS256 signing key; 32+ characters so it can't be brute-forced offline.
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_ttl_minutes: int = Field(default=30, ge=1, le=24 * 60)
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
