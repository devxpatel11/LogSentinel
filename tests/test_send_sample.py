"""scripts/send_sample.py: a second run of the same slice must not fail (post-release manual run).

Events carry the time they are sent, so a re-run sends the same idempotency keys with a different
payload; the API answers 409 (by design, C1). The script must count those batches as already sent
and exit 0, and any other 4xx must still stop it. The fake server below applies the same
idempotency rule as POST /v1/ingest: same key + same body = replay, same key + other body = 409.
"""

from __future__ import annotations

import hashlib
import json

import httpx
import pytest

import scripts.send_sample as send_sample


class FakeIngest:
    def __init__(self) -> None:
        self.stored: dict[str, str] = {}
        self.posts = 0
        self.reject_all = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.posts += 1
        if self.reject_all:
            return httpx.Response(401, json={"error": {"code": "unauthorized"}})
        body = json.loads(request.content)
        digest = hashlib.sha256(json.dumps(body["events"]).encode()).hexdigest()
        key = body["idempotency_key"]
        if key in self.stored and self.stored[key] != digest:
            return httpx.Response(409, json={"error": {"code": "conflict"}})
        self.stored.setdefault(key, digest)
        return httpx.Response(202, json={"accepted": len(body["events"]), "batch_id": key})


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path):  # type: ignore[no-untyped-def]
    log = tmp_path / "HDFS.log"
    log.write_text(
        "".join(f"081109 2036{i:02d} 1 INFO dfs.DataNode: line {i}\n" for i in range(25))
    )
    monkeypatch.setattr(send_sample, "HDFS", log)
    server = FakeIngest()
    real_client = httpx.Client

    def client(**kw):  # type: ignore[no-untyped-def]
        return real_client(transport=httpx.MockTransport(server), **kw)

    monkeypatch.setattr(send_sample.httpx, "Client", client)
    return server


ARGS = ["--key", "k", "--start-line", "0", "--lines", "25", "--batch", "10"]


def test_second_run_skips_batches_already_sent(fake, capsys) -> None:  # type: ignore[no-untyped-def]
    assert send_sample.main(ARGS) == 0
    assert "acknowledged 25 lines" in capsys.readouterr().out
    assert len(fake.stored) == 3  # batches of 10, 10, 5

    assert send_sample.main(ARGS) == 0  # used to stop with "error: HTTP 409"
    out = capsys.readouterr().out
    assert "acknowledged 0 lines" in out
    assert "skipped 25 lines already sent by an earlier run" in out
    assert len(fake.stored) == 3  # nothing new stored
    assert fake.posts == 6  # one request per batch: a 409 is not retried


def test_other_client_errors_still_stop_the_run(fake, capsys) -> None:  # type: ignore[no-untyped-def]
    fake.reject_all = True  # e.g. a revoked key: 401 must stop the run with exit 1
    assert send_sample.main(ARGS) == 1
    assert "error: HTTP 401" in capsys.readouterr().err
    assert fake.posts == 1
