"""Application configuration, loaded from environment variables.

Uses pydantic-settings so config is validated at startup rather than
failing deep inside request handling.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "ReserveX"
    environment: str = "development"
    debug: bool = True

    # Postgres is the single source of truth for all booking state.
    database_url: str = "postgresql+asyncpg://reservex:reservex@localhost:5432/reservex"
    # Sync URL used by Alembic migrations (asyncpg driver is not supported by Alembic's
    # default runner without extra async scaffolding, so migrations run sync).
    sync_database_url: str = "postgresql+psycopg://reservex:reservex@localhost:5432/reservex"

    # Redis is used only for pub/sub fan-out and ephemeral caching, never as the
    # authority on seat availability.
    redis_url: str = "redis://localhost:6379/0"
    redis_channel_seat_updates: str = "reservex:seat-updates"

    # Reservation hold duration in seconds (5 minutes).
    reservation_hold_seconds: int = 300

    # How often the expiry worker polls for expired reservations.
    expiry_worker_poll_interval_seconds: float = 2.0
    expiry_worker_batch_size: int = 100

    jwt_secret: str = "change-me-in-env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
