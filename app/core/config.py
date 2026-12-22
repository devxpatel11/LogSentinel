"""Typed application settings (B0).

Every value comes from the environment (or a local, git-ignored ``.env`` file), never from code.
Required values have no default, so a missing one stops the app at startup with a clear message
instead of failing later on the first request.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, ValidationError, model_validator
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

    # --- queue and worker (E0, E3) ---
    queue_name: str = "ingest"
    job_max_attempts: int = 4  # 1 run + 3 RQ retries; afterwards the batch counts as poison
    job_retry_intervals: list[int] = [5, 30, 120]  # seconds before retry 1, 2, 3 (backoff)
    job_timeout_seconds: int = 300
    sweep_interval_seconds: int = 30  # how often the worker looks for unprocessed batches
    sweep_min_age_seconds: int = 60  # only batches older than this (give the queue a chance)

    # --- model serving (I2) ---
    scoring_enabled: bool = True  # after parsing, the worker scores the sessions a batch touched
    model_dir: str = "models/registry"  # artefacts are loaded ONLY from here (docs/SECURITY.md)
    served_models: list[str] = ["logreg", "lstm"]  # names in model_versions that are scored
    decision_model: str = "logreg"  # the model whose decision counts (docs/FUSION.md)

    # --- incident analysis (M2) ---
    analysis_enabled: bool = True  # a new incident enqueues the multi-agent analysis job
    scribe_enabled: bool = False  # Week 12 gate: SCRIBE below the kill line, report built by code
    analysis_queue_name: str = "analysis"  # own queue + own worker: minutes-long LLM jobs must
    # never block log parsing on the ingest queue
    analysis_timeout_seconds: int = 900  # one deadline per incident (orchestrator -> FALLBACK)

    # --- live incident detection (Week 15, app/incidents/live.py; runs in the analysis worker) ---
    incident_detection_enabled: bool = True
    incident_detect_interval_seconds: int = 60
    incident_quiet_seconds: int = 120  # a session is complete when no event arrived for this long
    incident_gap_seconds: int = 600  # K1 grouping gap between sessions of one incident
    incident_max_new_per_pass: int = 20  # LLM06: bounded new analysis work per pass ...
    incident_max_pending: int = 50  # ... and no detection while this many wait for analysis
    incident_max_pending_per_source: int = 10  # ... at most this many of them from one source

    # --- web interface (O1) ---
    ui_secret: str | None = None  # signs the session cookie; unset = random per process (dev):
    # sessions then end when the API restarts. Set it in production (>= 32 random characters).
    ui_session_minutes: int = 480
    ui_cookie_secure: bool = False  # True behind HTTPS (the cookie is then never sent over HTTP)

    @model_validator(mode="after")
    def _production_secrets(self) -> Settings:
        """Week 16: production refuses a missing, short or example UI secret (the .env.example
        placeholder must never sign real sessions)."""
        if self.api_env == "prod":
            secret = self.ui_secret or ""
            if len(secret) < 32 or secret.startswith("change-me"):
                raise ValueError(
                    "UI_SECRET must be set to at least 32 random characters when API_ENV=prod"
                )
        return self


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
