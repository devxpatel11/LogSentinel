"""Shared pytest fixtures (B4).

Database tests run against a separate database named ``<DATABASE_URL db>_test`` that is created
on demand, migrated with Alembic once per session, and every test runs inside a transaction that
is rolled back, so tests never see each other's rows.

If Postgres is not reachable, database tests are skipped locally but FAIL in CI (env CI=true),
so a missing database can never turn a red build green.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]

# Week 2 API fixtures (api, clean_db, redis_client) live in their own module.
pytest_plugins = ["tests.api_fixtures"]


def alembic_config(url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


def derived_db_url(suffix: str) -> str:
    """DATABASE_URL with the database name changed to '<name>_<suffix>' (created if missing)."""
    from app.core.config import get_settings

    base = make_url(get_settings().database_url)
    target = base.set(database=f"{base.database}_{suffix}")
    admin = create_engine(base, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 3})
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target.database}
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    except Exception as exc:  # Postgres not reachable
        if os.environ.get("CI"):
            raise
        pytest.skip(  # noqa: B904 (skip is control flow, not error chaining)
            f"Postgres not reachable ({type(exc).__name__}); run: docker compose up -d db"
        )
    finally:
        admin.dispose()
    return target.render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def test_db_url() -> str:
    return derived_db_url("test")


@pytest.fixture(scope="session")
def engine(test_db_url: str) -> Iterator[Engine]:
    """Fresh schema for the session: downgrade to empty, then upgrade to head."""
    cfg = alembic_config(test_db_url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    eng = create_engine(test_db_url, connect_args={"connect_timeout": 5})
    yield eng
    eng.dispose()


@pytest.fixture()
def db_session(engine: Engine) -> Iterator[Session]:
    """A session inside an outer transaction that is always rolled back."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture(autouse=True)
def _no_scoring_enqueue(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Jobs run by a real RQ worker in tests would enqueue score_sessions against the DEFAULT
    database; tests that want the chain mark themselves ``@pytest.mark.scoring_chain``."""
    if request.node.get_closest_marker("scoring_chain") is None:
        monkeypatch.setattr("app.workers.jobs._enqueue_scoring", lambda bid: None)


@pytest.fixture(autouse=True)
def _no_model_unload(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """A simulated timeout must not unload a model on the real Ollama of the machine running the
    tests; the calls are recorded instead (tests/test_llm_client.py checks them)."""
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr("app.llm.client.unload_model", lambda m, b: calls.append((m, b)))
    return calls
