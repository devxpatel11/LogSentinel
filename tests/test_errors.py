"""C4: every error shares one JSON shape with a request_id, and none leaks internals."""

from __future__ import annotations

from sqlalchemy import Engine

from tests.api_fixtures import Api, build_api


def assert_error_shape(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert set(body) == {"error"}
    err = body["error"]
    assert err["code"] == code
    assert isinstance(err["message"], str) and err["message"]
    assert err["request_id"] == resp.headers["X-Request-ID"]
    for leak in ("Traceback", 'File "', "sqlalchemy", "psycopg", "SELECT ", ".py"):
        assert leak not in resp.text


def test_401_shape(api: Api) -> None:
    assert_error_shape(api.client.post("/v1/ingest", json={}), 401, "unauthorized")


def test_413_shape(api: Api) -> None:
    _, key = api.make_key()
    resp = api.client.post(
        "/v1/ingest",
        content=b"{" + b" " * (3 * 1024 * 1024) + b"}",
        headers={"X-API-Key": key, "Content-Type": "application/json"},
    )
    assert_error_shape(resp, 413, "payload_too_large")


def test_422_shape_without_echoing_input(api: Api) -> None:
    _, key = api.make_key()
    secret = "user@example.com-should-not-be-echoed"
    resp = api.client.post(
        "/v1/ingest",
        json={"source": "s", "idempotency_key": "k", "events": [{"ts": secret, "line": "x"}]},
        headers={"X-API-Key": key},
    )
    assert_error_shape(resp, 422, "validation_error")
    assert secret not in resp.text
    assert resp.json()["error"]["details"][0]["loc"] == ["events", 0, "ts"]


def test_429_shape(clean_db: Engine, test_db_url: str, redis_client) -> None:
    api = build_api(clean_db, test_db_url, rate_limit_per_minute=1)
    _, key = api.make_key()
    api.client.get("/v1/whoami", headers={"X-API-Key": key})
    resp = api.client.get("/v1/whoami", headers={"X-API-Key": key})
    assert_error_shape(resp, 429, "rate_limited")
    assert "Retry-After" in resp.headers


def test_404_and_405_shape(api: Api) -> None:
    assert_error_shape(api.client.get("/nope"), 404, "not_found")
    assert_error_shape(api.client.delete("/health"), 405, "method_not_allowed")


def test_forced_500_shape_no_stack_trace(api: Api) -> None:
    @api.app.get("/test-boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail /srv/app/db.py SELECT * FROM api_keys")

    resp = api.client.get("/test-boom")
    assert_error_shape(resp, 500, "internal_error")
    assert "secret internal detail" not in resp.text


def test_database_unavailable_is_503_with_retry_after(api: Api) -> None:
    """P1: a lost database connection is temporary; tell the client to resend (same key)."""
    from sqlalchemy.exc import OperationalError

    @api.app.get("/test-db-down")
    def db_down() -> None:
        raise OperationalError(
            "SELECT 1", {}, Exception("terminating connection due to administrator command")
        )

    resp = api.client.get("/test-db-down")
    assert_error_shape(resp, 503, "service_unavailable")
    assert resp.headers["Retry-After"] == "5"
    assert "administrator command" not in resp.text and "SELECT" not in resp.text
