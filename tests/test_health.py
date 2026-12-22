"""B0/B4: health endpoint, settings, request logging."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.core.config import SettingsError, load_settings
from app.core.logging import ACCESS_LOGGER
from app.db.session import get_db
from app.main import create_app
from tests.conftest import ROOT


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def access_lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == ACCESS_LOGGER]


def test_health_ok(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": __version__}


def test_every_response_has_request_id(client: TestClient) -> None:
    resp = client.get("/health")
    assert len(resp.headers["X-Request-ID"]) >= 8
    # A well-formed incoming ID is reused, so callers can correlate logs.
    resp = client.get("/health", headers={"X-Request-ID": "trace-12345678"})
    assert resp.headers["X-Request-ID"] == "trace-12345678"
    # A malformed one is replaced (never echo arbitrary client text into logs).
    resp = client.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert resp.headers["X-Request-ID"] != "bad id\nwith newline"


def test_missing_required_setting_raises_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_settings(_env_file=None)


@pytest.mark.parametrize("secret", [None, "short", "change-me-fake-ui-secret-padded-to-40-chars"])
def test_production_refuses_a_weak_or_example_ui_secret(secret) -> None:
    base = {"database_url": "postgresql+psycopg://u:p@h/d", "redis_url": "redis://h:6379/0"}
    with pytest.raises(SettingsError, match="UI_SECRET"):
        load_settings(_env_file=None, api_env="prod", ui_secret=secret, **base)
    assert load_settings(_env_file=None, api_env="dev", ui_secret=secret, **base)  # dev: allowed
    ok = load_settings(_env_file=None, api_env="prod", ui_secret="x" * 64, **base)
    assert ok.api_env == "prod"


def test_app_refuses_to_start_without_settings(tmp_path) -> None:
    """Start a real interpreter with an empty environment: import must fail with our message."""
    env = {k: v for k, v in os.environ.items() if k not in {"DATABASE_URL", "REDIS_URL"}}
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=tmp_path,  # no .env file here
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode != 0
    assert "DATABASE_URL" in proc.stderr and "REDIS_URL" in proc.stderr


def test_request_log_is_json_without_body(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    secret_body = "super-secret-body-value"
    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER):
        client.post("/health?token=abc", content=secret_body)  # 405, but still logged
    records = access_lines(caplog)
    assert records, "no access log line written"
    from app.core.logging import JsonFormatter

    line = JsonFormatter().format(records[-1])
    data = json.loads(line)
    assert {"method", "path", "status", "duration_ms", "request_id"} <= data.keys()
    assert data["path"] == "/health"  # query string not logged
    assert secret_body not in line and "token=abc" not in line


def test_very_long_path_is_404_and_log_truncated(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    long_path = "/" + "a" * 5000
    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER):
        resp = client.get(long_path)
    assert resp.status_code == 404
    fields = access_lines(caplog)[-1].fields  # type: ignore[attr-defined]
    assert len(fields["path"]) <= 256


def test_ready_reports_database_down() -> None:
    """Negative case: database unreachable -> 503, not a stack trace."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    app = create_app()

    def broken_db():
        engine = create_engine(
            "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none",
            connect_args={"connect_timeout": 1},
        )
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_db] = broken_db
    resp = TestClient(app).get("/health/ready")
    assert resp.status_code == 503
    assert resp.json()["database"] == "down"


def test_settings_defaults_are_sane() -> None:
    s = load_settings(database_url="postgresql+psycopg://u:p@h/d", redis_url="redis://h:6379/0")
    assert s.max_events_per_batch == 1000
    assert s.max_line_bytes == 8192
    assert s.max_body_bytes == 2 * 1024 * 1024
