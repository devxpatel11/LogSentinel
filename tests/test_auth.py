"""C0: API-key authentication."""

from __future__ import annotations

import logging
import re

import pytest
from sqlalchemy import text

from app.core.security import KEY_PREFIX, generate_api_key, hash_api_key, hashes_match
from scripts.create_api_key import main as create_key_main
from tests.api_fixtures import Api


def test_generated_keys_are_random_and_prefixed() -> None:
    keys = {generate_api_key() for _ in range(100)}
    assert len(keys) == 100
    assert all(k.startswith(KEY_PREFIX) and len(k) >= 40 for k in keys)


def test_hash_is_sha256_hex_and_compare_is_exact() -> None:
    h = hash_api_key("lsk_example")
    assert re.fullmatch(r"[0-9a-f]{64}", h)
    assert hashes_match(h, hash_api_key("lsk_example"))
    assert not hashes_match(h, hash_api_key("lsk_examplf"))


def test_valid_key_200(api: Api) -> None:
    key_id, key = api.make_key("demo")
    resp = api.client.get("/v1/whoami", headers={"X-API-Key": key})
    assert resp.status_code == 200
    assert resp.json() == {"api_key_id": key_id, "name": "demo"}


@pytest.mark.parametrize(
    "headers",
    [
        {},  # missing
        {"X-API-Key": ""},  # empty
        {"X-API-Key": "lsk_wrong"},  # unknown
        {"X-API-Key": "x" * 5000},  # absurdly long
    ],
    ids=["missing", "empty", "unknown", "too-long"],
)
def test_bad_key_401_same_message(api: Api, headers: dict[str, str]) -> None:
    resp = api.client.get("/v1/whoami", headers=headers)
    assert resp.status_code == 401
    body = resp.json()["error"]
    assert body["code"] == "unauthorized"
    assert body["message"] == "Invalid or missing API key."


def test_revoked_key_401_same_message_as_unknown(api: Api) -> None:
    _, key = api.make_key("old", revoked=True)
    resp = api.client.get("/v1/whoami", headers={"X-API-Key": key})
    assert resp.status_code == 401
    assert resp.json()["error"]["message"] == "Invalid or missing API key."


def test_raw_key_not_in_logs(api: Api, caplog: pytest.LogCaptureFixture) -> None:
    _, key = api.make_key()
    with caplog.at_level(logging.DEBUG):
        api.client.get("/v1/whoami", headers={"X-API-Key": key})
        api.client.get("/v1/whoami", headers={"X-API-Key": key + "x"})
    logged = "\n".join(r.getMessage() + str(getattr(r, "fields", "")) for r in caplog.records)
    assert key not in logged
    assert hash_api_key(key) not in logged


def test_raw_key_not_stored_in_any_table(api: Api) -> None:
    _, key = api.make_key()
    api.client.get("/v1/whoami", headers={"X-API-Key": key})
    with api.sessions() as db:
        tables = db.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
        for table in tables:
            dump = db.execute(text(f'SELECT CAST(t AS text) FROM "{table}" t')).scalars().all()
            assert not any(key in row for row in dump), f"raw key found in {table}"


def test_create_key_script_prints_key_once_and_stores_hash(
    api: Api, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import scripts.create_api_key as script

    monkeypatch.setattr(script, "get_sessionmaker", lambda: api.sessions)
    assert create_key_main(["--name", "cli"]) == 0
    key = capsys.readouterr().out.strip()
    assert key.startswith(KEY_PREFIX)
    assert api.client.get("/v1/whoami", headers={"X-API-Key": key}).status_code == 200
    # revoke via the script, then the key stops working
    key_id = api.client.get("/v1/whoami", headers={"X-API-Key": key}).json()["api_key_id"]
    assert create_key_main(["--revoke", str(key_id)]) == 0
    assert api.client.get("/v1/whoami", headers={"X-API-Key": key}).status_code == 401
