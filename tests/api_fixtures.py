"""Fixtures for API tests that need Postgres and Redis (Week 2).

Unlike ``db_session`` (rolled back), these tests commit for real -- the ingest endpoint commits and
the concurrency test needs two real connections -- so tables are truncated before each test.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import pytest
import redis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings, load_settings
from app.core.security import generate_api_key, hash_api_key
from app.db.models import ApiKey
from app.db.session import get_db
from app.main import create_app

TEST_REDIS_DB = 15


def redis_test_url() -> str:
    """Same Redis server as REDIS_URL, but database 15, which tests may flush freely."""
    parts = urlsplit(get_settings().redis_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{TEST_REDIS_DB}", "", ""))


@dataclass
class Api:
    app: FastAPI
    client: TestClient
    sessions: sessionmaker[Session]

    def make_key(self, name: str = "test", revoked: bool = False) -> tuple[int, str]:
        key = generate_api_key()
        with self.sessions() as db:
            row = ApiKey(name=name, key_hash=hash_api_key(key))
            if revoked:
                from datetime import UTC, datetime

                row.revoked_at = datetime.now(UTC)
            db.add(row)
            db.commit()
            return row.id, key

    def count(self, table: str) -> int:
        with self.sessions() as db:
            return int(db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


@pytest.fixture()
def redis_client() -> Iterator[redis.Redis]:
    client = redis.Redis.from_url(redis_test_url(), socket_timeout=2)
    try:
        client.ping()
    except redis.RedisError:
        if os.environ.get("CI"):
            raise
        pytest.skip("Redis not reachable; run: docker compose up -d redis")
    client.flushdb()
    yield client
    client.flushdb()
    client.close()


def build_api(engine: Engine, test_db_url: str, **overrides: object) -> Api:
    values: dict[str, object] = {
        "database_url": test_db_url,
        "redis_url": redis_test_url(),
        "api_env": "test",
    }
    settings = load_settings(**{**values, **overrides})
    app = create_app(settings)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def _db() -> Iterator[Session]:
        with sessions() as s:
            yield s

    app.dependency_overrides[get_db] = _db
    return Api(app=app, client=TestClient(app), sessions=sessions)


def _truncate(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE llm_calls, anomaly_scores, model_versions, session_events, log_events, ingest_batches,"
                " sources, api_keys, templates, parser_state, runbook_chunks, feedback, incident_sessions, incident_events, incidents, incident_memory RESTART IDENTITY CASCADE"
            )
        )


@pytest.fixture()
def clean_db(engine: Engine) -> Iterator[Engine]:
    """Empty tables before AND after: committed rows must not leak into other tests."""
    _truncate(engine)
    yield engine
    _truncate(engine)


@pytest.fixture()
def api(clean_db: Engine, test_db_url: str, redis_client: redis.Redis) -> Api:
    return build_api(clean_db, test_db_url)
