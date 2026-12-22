"""scripts/tail_send.py: the continuous sender (log shipper) for a growing log file.

The fake server applies the same idempotency rule as POST /v1/ingest (same key + same body =
replay, same key + other body = 409) and records every line it stores, so each test can check
that every line arrives exactly once, in order, whatever happens in between.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

import scripts.tail_send as ts


class FakeIngest:
    def __init__(self) -> None:
        self.batches: dict[str, str] = {}  # key -> body digest
        self.lines: list[str] = []  # every stored line, in arrival order
        self.posts = 0
        self.replays = 0
        self.script: list[httpx.Response | Exception] = []  # forced answers, used first

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.posts += 1
        if self.script:
            forced = self.script.pop(0)
            if isinstance(forced, Exception):
                raise forced
            return forced
        body = json.loads(request.content)
        assert request.headers["X-API-Key"] == "k"
        assert 1 <= len(body["events"]) <= ts.MAX_EVENTS
        assert len(request.content) < 2 * 1024 * 1024
        for ev in body["events"]:
            assert ev["line"].strip() and "\x00" not in ev["line"]
            assert len(ev["line"].encode()) <= ts.MAX_LINE_BYTES
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        key = body["idempotency_key"]
        if key in self.batches:
            if self.batches[key] != digest:
                return httpx.Response(409, json={"error": {"code": "conflict"}})
            self.replays += 1
            return httpx.Response(202, json={"accepted": len(body["events"]), "batch_id": key})
        self.batches[key] = digest
        self.lines.extend(ev["line"] for ev in body["events"])
        return httpx.Response(202, json={"accepted": len(body["events"]), "batch_id": key})


class Clock:
    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


@pytest.fixture
def env(tmp_path: Path):  # type: ignore[no-untyped-def]
    server = FakeIngest()
    clock = Clock()
    client = httpx.Client(
        base_url="http://test", headers={"X-API-Key": "k"}, transport=httpx.MockTransport(server)
    )
    log = tmp_path / "app.log"
    state = tmp_path / "app.log.tailsend.json"

    def tailer(**kw) -> ts.Tailer:  # type: ignore[no-untyped-def]
        opts = {"batch": 10, "flush_seconds": 2.0, "clock": clock, "sleep": clock.sleep,
                "log": lambda m: None} | kw  # fmt: skip
        return ts.Tailer(log, "web-1", client, state, **opts)

    yield server, clock, log, state, tailer
    client.close()


def write(path: Path, lines: list[str], newline_at_end: bool = True) -> None:
    with path.open("ab") as fh:
        fh.write(("\n".join(lines) + ("\n" if newline_at_end else "")).encode())


def L(a: int, b: int) -> list[str]:
    return [f"line {i}" for i in range(a, b)]


def test_sends_all_lines_in_batches_and_a_restart_sends_nothing_twice(env) -> None:  # type: ignore[no-untyped-def]
    server, _, log, state, tailer = env
    write(log, L(0, 25))
    assert tailer().step(final=True) == 25
    assert server.lines == L(0, 25)
    assert len(server.batches) == 3  # 10 + 10 + 5
    saved = json.loads(state.read_text())
    assert (
        saved["line"] == 25 and saved["offset"] == log.stat().st_size and saved["pending"] is None
    )

    assert tailer().step(final=True) == 0  # a restart reads the state: nothing new to send
    assert server.posts == 3


def test_follows_the_file_as_it_grows(env) -> None:  # type: ignore[no-untyped-def]
    server, clock, log, _, tailer = env
    t = tailer()
    write(log, L(0, 3))
    assert t.step() == 0  # 3 lines, batch not full, not yet waited flush_seconds
    clock.t += 2.0
    assert t.step() == 3  # the oldest line waited 2 s: flushed
    write(log, L(3, 15))
    assert t.step() == 10  # a full batch goes at once; 2 lines wait
    clock.t += 2.0
    assert t.step() == 2
    assert server.lines == L(0, 15)


def test_a_half_written_last_line_waits_for_its_newline(env) -> None:  # type: ignore[no-untyped-def]
    server, _, log, _, tailer = env
    t = tailer()
    write(log, ["line 0", "line 1 is still being wri"], newline_at_end=False)
    assert t.step(final=True) == 1
    write(log, ["tten"])  # the writer finishes the line
    assert t.step(final=True) == 1
    assert server.lines == ["line 0", "line 1 is still being written"]


def test_crash_after_sending_resends_the_same_batch_as_a_replay(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    server, _, log, state, tailer = env
    write(log, L(0, 25))
    real_save = ts.State.save
    saves = {"n": 0}

    def crash_after_first_post(self, path):  # type: ignore[no-untyped-def]
        saves["n"] += 1
        if saves["n"] == 3:  # 1: file seen, 2: batch 1 pending, 3: batch 1 acknowledged
            raise KeyboardInterrupt  # the process dies right after the API stored batch 1
        real_save(self, path)

    monkeypatch.setattr(ts.State, "save", crash_after_first_post)
    with pytest.raises(KeyboardInterrupt):
        tailer().step(final=True)
    assert server.lines == L(0, 10)
    assert json.loads(state.read_text())["pending"]["count"] == 10

    monkeypatch.setattr(ts.State, "save", real_save)
    assert tailer().step(final=True) == 25  # batch 1 again (a replay), then batches 2 and 3
    assert server.replays == 1
    assert server.lines == L(0, 25)  # every line stored exactly once


def test_rotation_and_truncation_start_again_at_the_top(env, tmp_path) -> None:  # type: ignore[no-untyped-def]
    server, _, log, _, tailer = env
    t = tailer()
    write(log, L(0, 12))
    t.step(final=True)

    log.rename(tmp_path / "app.log.1")  # rotation: a new file takes the name
    write(log, ["new 0", "new 1"])
    assert t.step(final=True) == 2

    log.write_bytes(b"")  # truncation of the same file, then new content
    write(log, ["cut 0"])
    assert t.step(final=True) == 1
    assert server.lines == L(0, 12) + ["new 0", "new 1", "cut 0"]
    assert len(server.batches) == 4  # 10 + 2 from the first file, 2 + 1 after: no key reused
    assert t.state.gen == 1  # the truncation started a new generation of keys


def test_lines_the_api_would_refuse_are_made_acceptable(env) -> None:  # type: ignore[no-untyped-def]
    server, _, log, _, tailer = env
    long_line = "é" * 6000  # 12,000 bytes in UTF-8
    write(log, ["first", "", "   ", "nul\x00here", long_line, "last\r"])
    assert tailer().step(final=True) == 4  # the two blank lines are skipped
    assert server.lines[0] == "first"
    assert server.lines[1] == "nul�here"
    assert len(server.lines[2].encode()) <= ts.MAX_LINE_BYTES and set(server.lines[2]) == {"é"}
    assert server.lines[3] == "last"  # Windows line ending removed


def test_a_big_backlog_respects_the_body_size_limit(env) -> None:  # type: ignore[no-untyped-def]
    server, _, log, _, tailer = env
    write(log, ["x" * 8000] * 600)  # 600 lines of 8 KB = 4.8 MB: needs several requests
    assert tailer(batch=1000).step(final=True) == 600
    assert len(server.lines) == 600 and server.posts >= 4  # fake asserts each body < 2 MB


def test_rate_limits_server_errors_and_outages_are_waited_out(env) -> None:  # type: ignore[no-untyped-def]
    server, clock, log, _, tailer = env
    server.script = [
        httpx.Response(429, headers={"Retry-After": "31"}),
        httpx.Response(503),
        httpx.ConnectError("connection refused"),
    ]
    write(log, L(0, 5))
    assert tailer().step(final=True) == 5
    assert clock.slept == [31.0, 2.0, 4.0]  # Retry-After, then a growing pause
    assert server.lines == L(0, 5)


def test_a_wrong_key_stops_with_exit_code_1(env, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    server, _, log, _, _ = env
    write(log, L(0, 5))
    server.script = [httpx.Response(401, json={"error": {"code": "unauthorized"}})]
    real_client = httpx.Client
    monkeypatch.setattr(
        ts.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(server), **kw)
    )
    assert ts.main(["--file", str(log), "--source", "web-1", "--key", "bad", "--once"]) == 1
    assert "error: HTTP 401" in capsys.readouterr().err
    assert json.loads(log.with_name("app.log.tailsend.json").read_text())["line"] == 0


def test_from_end_skips_what_is_already_in_a_new_file(env) -> None:  # type: ignore[no-untyped-def]
    server, _, log, _, tailer = env
    write(log, L(0, 7))
    t = tailer(from_end=True)
    assert t.step(final=True) == 0
    write(log, ["fresh"])
    assert t.step(final=True) == 1
    assert server.lines == ["fresh"]
    assert t.state.line == 8  # line numbers still count the skipped lines


def test_main_once_prints_a_summary(env, monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    server, _, log, _, _ = env
    write(log, L(0, 3))
    real_client = httpx.Client
    monkeypatch.setattr(
        ts.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(server), **kw)
    )
    assert ts.main(["--file", str(log), "--source", "web-1", "--key", "k", "--once"]) == 0
    assert "sent 3 lines from app.log as 'web-1'" in capsys.readouterr().out
    monkeypatch.delenv("LOGSENTINEL_API_KEY", raising=False)
    assert ts.main(["--file", str(log), "--source", "web-1"]) == 2  # no key: refuses to start


def test_demo_writer_and_sender_together(env, tmp_path) -> None:  # type: ignore[no-untyped-def]
    import scripts.write_demo_log as wdl

    server, _, log, _, tailer = env
    src = tmp_path / "HDFS.log"
    src.write_text(
        "".join(f"081109 2036{i:02d} 1 INFO dfs.DataNode: line {i}\n" for i in range(30))
    )
    args = ["--out", str(log), "--rate", "0", "--lines", "12", "--start-line", "5",
            "--source-file", str(src)]  # fmt: skip
    assert wdl.main(args) == 0
    assert tailer().step(final=True) == 12
    assert server.lines[0].endswith("line 5") and server.lines[-1].endswith("line 16")
