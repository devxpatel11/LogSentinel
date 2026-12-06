"""Typed application settings (B0).

Every value comes from the environment (or a local, git-ignored ``.env`` file), never from code.
Required values have no default, so a missing one stops the app at startup with a clear message
instead of failing later on the first request.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- required (no default: the app must not start without them) ---
    database_url: str = Field(description="SQLAlchemy URL, e.g. postgresql+psycopg://u:p@host/db")
    redis_url: str = Field(description="Redis URL, e.g. redis://localhost:6379/0")

    # --- general ---
    api_env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"

    # --- ingest limits (C1) ---
    max_body_bytes: int = 2 * 1024 * 1024  # 2 MB per request body
    max_events_per_batch: int = 1000
    max_line_bytes: int = 8 * 1024  # 8 KB per line (UTF-8 bytes)
    max_future_skew_seconds: int = 300  # reject events stamped > 5 min in the future

    # --- rate limiting (C3) ---
    rate_limit_per_minute: int = 600
    rate_limit_fail_open: bool = True  # if Redis is down: True = allow, False = 503

    # --- parsing (D3) ---
    parser: Literal["own", "drain3"] = "drain3"


class SettingsError(RuntimeError):
    """Raised when required settings are missing or invalid."""


def load_settings(**overrides: object) -> Settings:
    """Build Settings and turn pydantic's error into one readable startup message."""
    try:
        return Settings(**overrides)  # type: ignore[arg-type]
    except ValidationError as exc:
        problems = []
        for err in exc.errors():
            name = ".".join(str(p) for p in err["loc"]).upper()
            problems.append(f"{name}: {err['msg']}")
        raise SettingsError(
            "Invalid or missing settings (set them as environment variables or in .env): "
            + "; ".join(problems)
        ) from None


@lru_cache
def get_settings() -> Settings:
    """Cached settings for the running process (one parse per worker)."""
    return load_settings()
