"""C1: POST /v1/ingest. Test table (TESTER, C1) -- every row implemented or deferred with reason.

| ID  | Case                                   | Expected                                   | Test |
|-----|----------------------------------------|--------------------------------------------|------|
| I01 | valid batch                            | 202 {accepted, batch_id}; rows stored      | test_valid_batch |
| I02 | empty events list                      | 422 validation_error                       | test_empty_batch_422 |
| I03 | exactly 1,000 events                   | 202                                        | test_event_count_boundary[1000] |
| I04 | 1,001 events                           | 422 (limit)                                | test_event_count_boundary[1001] |
| I05 | line of exactly 8,192 bytes            | 202                                        | test_line_size_boundary[8192] |
| I06 | line of 8,193 bytes                    | 422                                        | test_line_size_boundary[8193] |
| I07 | multi-byte line, 8,192 bytes, < chars  | limit counts bytes, not characters         | test_line_limit_counts_utf8_bytes |
| I08 | body > 2 MB (with / without length)    | 413 payload_too_large                      | test_body_over_2mb_413, _chunked_413 |
| I09 | non-UTF-8 bytes in body                | 400 bad_request (cannot decode), not 500   | test_non_utf8_body_400 |
| I10 | bad timestamp string                   | 422                                        | test_bad_timestamp_422 |
| I11 | naive timestamp (no zone)              | 422                                        | test_naive_timestamp_422 |
| I12 | future timestamp (> 5 min skew)        | 422                                        | test_future_timestamp_422 |
| I13 | duplicate idempotency key, same body   | 202, same ack, header replay, rows once    | test_duplicate_batch_stored_once |
| I14 | same key, different body               | 409 conflict                               | test_same_key_different_payload_409 |
| I15 | same key, different source             | separate batch, stored                     | test_same_key_different_source |
| I16 | two concurrent duplicate requests      | rows stored once, same batch_id            | test_concurrent_duplicates_stored_once |
| I17 | missing auth                           | 401                                        | test_missing_auth_401 |
| I18 | NUL character in line                  | 422 (Postgres text cannot hold NUL)        | test_nul_character_422 |
| I19 | unknown extra field                    | 422 (extra=forbid catches typos)           | test_extra_field_422 |
| I20 | redaction hook called before storage   | stored line == redact(line)                | test_lines_pass_through_redact |

Rejection condition for the week: any limit case returning a code other than the one documented
in docs/API.md, or a duplicate batch increasing the row count.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import pytest

from tests.api_fixtures import Api

TS = "2026-12-01T10:00:00Z"  # safely in the past (future timestamps are rejected)


def batch(n: int = 3, key: str = "b1", source: str = "hdfs", line: str = "x") -> dict:
    return {
        "source": source,
        "idempotency_key": key,
        "events": [{"ts": TS, "line": f"{line} {i}" if line == "x" else line} for i in range(n)],
    }


@pytest.fixture()
def key(api: Api) -> str:
    return api.make_key()[1]


def post(api: Api, key: str, body: object, **kw):
    return api.client.post("/v1/ingest", json=body, headers={"X-API-Key": key}, **kw)


def test_valid_batch(api: Api, key: str) -> None:
    resp = post(api, key, batch(3))
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["accepted"] == 3 and len(body["batch_id"]) == 36
    assert api.count("log_events") == 3
    assert api.count("ingest_batches") == 1


def test_empty_batch_422(api: Api, key: str) -> None:
    resp = post(api, key, batch(0))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("n,status", [(1000, 202), (1001, 422)])
def test_event_count_boundary(api: Api, key: str, n: int, status: int) -> None:
    assert post(api, key, batch(n)).status_code == status


@pytest.mark.parametrize("size,status", [(8192, 202), (8193, 422)])
def test_line_size_boundary(api: Api, key: str, size: int, status: int) -> None:
    resp = post(api, key, batch(1, line="a" * size))
    assert resp.status_code == status


def test_line_limit_counts_utf8_bytes(api: Api, key: str) -> None:
    line = "é" * 4097  # 4,097 characters but 8,194 bytes in UTF-8
    resp = post(api, key, batch(1, line=line))
    assert resp.status_code == 422
    assert "bytes" in resp.json()["error"]["details"][0]["msg"]


def test_body_over_2mb_413(api: Api, key: str) -> None:
    big = batch(300, line="b" * 8000)  # ~2.4 MB of JSON
    resp = post(api, key, big)
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "payload_too_large"
    assert api.count("log_events") == 0


def test_body_over_2mb_chunked_413(api: Api, key: str) -> None:
    """No Content-Length (chunked upload): the middleware counts bytes as they stream in."""
    chunk = b" " * 65536

    def body():
        yield b'{"source":"s","idempotency_key":"k","events":['
        for _ in range(40):  # 40 x 64 KB = 2.5 MB
            yield chunk
        yield b"]}"

    resp = api.client.post(
        "/v1/ingest", content=body(), headers={"X-API-Key": key, "Content-Type": "application/json"}
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "payload_too_large"


def test_non_utf8_body_400(api: Api, key: str) -> None:
    raw = (
        b'{"source":"s","idempotency_key":"k","events":[{"ts":"'
        + TS.encode()
        + b'","line":"\xff\xfe"}]}'
    )
    resp = api.client.post(
        "/v1/ingest",
        content=raw,
        headers={"X-API-Key": key, "Content-Type": "application/json"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "bad_request"


def test_bad_timestamp_422(api: Api, key: str) -> None:
    body = batch(1)
    body["events"][0]["ts"] = "yesterday-ish"
    assert post(api, key, body).status_code == 422


def test_naive_timestamp_422(api: Api, key: str) -> None:
    body = batch(1)
    body["events"][0]["ts"] = "2026-12-06T10:00:00"
    assert post(api, key, body).status_code == 422


def test_future_timestamp_422(api: Api, key: str) -> None:
    body = batch(1)
    body["events"][0]["ts"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    resp = post(api, key, body)
    assert resp.status_code == 422
    assert resp.json()["error"]["details"][0]["loc"] == ["events", 0, "ts"]


def test_duplicate_batch_stored_once(api: Api, key: str) -> None:
    first = post(api, key, batch(5, key="dup"))
    second = post(api, key, batch(5, key="dup"))
    assert first.status_code == second.status_code == 202
    assert first.json() == second.json()
    assert second.headers.get("Idempotent-Replayed") == "true"
    assert api.count("log_events") == 5


def test_same_key_different_payload_409(api: Api, key: str) -> None:
    assert post(api, key, batch(2, key="k")).status_code == 202
    resp = post(api, key, batch(3, key="k"))
    assert resp.status_code == 409
    assert api.count("log_events") == 2


def test_same_key_different_source(api: Api, key: str) -> None:
    a = post(api, key, batch(2, key="k", source="hdfs"))
    b = post(api, key, batch(2, key="k", source="bgl"))
    assert a.status_code == b.status_code == 202
    assert a.json()["batch_id"] != b.json()["batch_id"]
    assert api.count("log_events") == 4


def test_concurrent_duplicates_stored_once(api: Api, key: str) -> None:
    """Two threads send the same batch at the same moment; Postgres serialises on the key."""
    results: list[tuple[int, dict]] = []
    barrier = threading.Barrier(2)

    def send() -> None:
        barrier.wait()
        r = post(api, key, batch(200, key="race"))
        results.append((r.status_code, r.json()))

    threads = [threading.Thread(target=send) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert [s for s, _ in results] == [202, 202]
    assert results[0][1] == results[1][1]
    assert api.count("log_events") == 200
    assert api.count("ingest_batches") == 1


def test_missing_auth_401(api: Api) -> None:
    resp = api.client.post("/v1/ingest", json=batch(1))
    assert resp.status_code == 401


def test_nul_character_422(api: Api, key: str) -> None:
    assert post(api, key, batch(1, line="bad\x00line")).status_code == 422


def test_extra_field_422(api: Api, key: str) -> None:
    body = batch(1)
    body["sorce"] = "typo"
    assert post(api, key, body).status_code == 422


def test_lines_pass_through_redact(api: Api, key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.api.ingest as ingest_module

    monkeypatch.setattr(ingest_module, "redact", lambda line: "<REDACTED>")
    assert post(api, key, batch(2)).status_code == 202
    with api.sessions() as db:
        from sqlalchemy import text

        lines = db.execute(text("SELECT raw_line FROM log_events")).scalars().all()
    assert lines == ["<REDACTED>", "<REDACTED>"]


def test_real_redaction_before_storage(api: Api, key: str) -> None:
    """C2 live: personal data never reaches the table; internal node IPs and block IDs stay."""
    secret_line = "login alice@example.com from 203.0.113.5 via 10.251.30.6 blk_-160 Bearer abc.def"
    assert post(api, key, batch(1, line=secret_line)).status_code == 202
    with api.sessions() as db:
        from sqlalchemy import text

        stored = db.execute(text("SELECT raw_line FROM log_events")).scalar_one()
    assert stored == "login <EMAIL> from <IP> via 10.251.30.6 blk_-160 Bearer <TOKEN>"


def test_bulk_insert_keeps_line_order_and_fields(api: Api, key: str) -> None:
    """P0: the one-statement insert stores every event with its own timestamp, key and batch id,
    and ids follow the line order (the worker reads a batch ORDER BY id)."""
    body = batch(500, key="order")
    for i, ev in enumerate(body["events"]):
        ev["ts"] = (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=i)).isoformat()
    resp = post(api, key, body)
    assert resp.status_code == 202, resp.text
    from sqlalchemy import text

    with api.sessions() as db:
        rows = db.execute(
            text("SELECT raw_line, ts, idempotency_key, batch_id FROM log_events ORDER BY id")
        ).all()
    assert [r.raw_line for r in rows] == [f"x {i}" for i in range(500)]
    assert [r.idempotency_key for r in rows] == [f"order:{i}" for i in range(500)]
    assert rows[0].ts == datetime(2026, 1, 1, tzinfo=UTC)
    assert rows[-1].ts == datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=499)
    assert {str(r.batch_id) for r in rows} == {resp.json()["batch_id"]}
