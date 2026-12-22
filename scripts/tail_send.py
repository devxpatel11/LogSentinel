"""Follow a growing log file and send its new lines to LogSentinel, without stopping.

    python scripts/tail_send.py --file /var/log/app.log --source web-1 [--key KEY]
        [--url http://127.0.0.1:8000] [--batch 500] [--flush-seconds 2] [--poll 1]
        [--state FILE] [--from-end] [--once]

This is the "postman" a company runs on each server (a small log shipper). It does what
``tail -F`` does and posts the new lines to ``POST /v1/ingest`` in batches:

* A batch is sent when it holds --batch lines (at most 1,000, the API limit), when it nears the
  2 MB body limit, or when its oldest line has waited --flush-seconds.
* Only complete lines are sent. A last line without its newline waits until the writer finishes
  it.
* Its place in the file is kept in a small JSON state file (default ``<file>.tailsend.json``), so
  a restart goes on where it stopped and skips nothing. The place only moves after the API has
  acknowledged a batch.
* Before a batch is sent it is written to the state file ("pending"). If the process dies after
  sending but before saving, the next start sends that exact batch again (same lines, same key,
  same time stamps), and the API answers with a replay instead of storing it twice.
* 429 (rate limit) waits for Retry-After; 5xx and network errors are retried with a growing
  pause (2 s up to 60 s) for as long as it takes. Any other 4xx (wrong key, bad request) stops
  the program with exit code 1, because retrying cannot fix it.
* Lines the API would refuse are made acceptable: blank lines are skipped (they still count for
  line numbers), NUL characters are replaced and lines longer than 8 KB are cut to 8 KB.
* If the file is replaced (log rotation: a different file at the same path) or truncated, it
  starts again at the top of the new file. Lines written to the old file after the last read are
  not sent (rotate after a final read, or use a shipper such as Vector for that case).

Each event gets the time the line was first read as its ``ts`` (like scripts/send_sample.py).
--once sends what is in the file now and exits (for a cron job or a test). Ctrl+C stops it
safely: anything not yet acknowledged is read again on the next start.
The key comes from --key or the LOGSENTINEL_API_KEY environment variable.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

MAX_EVENTS = 1000  # API: max_events_per_batch
MAX_LINE_BYTES = 8 * 1024  # API: max_line_bytes
BODY_BUDGET = 1_500_000  # API: max_body_bytes is 2 MB; keep a margin for JSON escaping
READ_CHUNK = 4 * 1024 * 1024  # bytes read from the file per poll


class Fatal(Exception):
    """A response that retrying cannot fix (wrong key, request refused)."""


def clean_line(raw: bytes) -> str:
    """One line as the API accepts it: UTF-8, no NUL, at most MAX_LINE_BYTES bytes."""
    text = raw.rstrip(b"\r").decode("utf-8", errors="replace").replace("\x00", "�")
    data = text.encode("utf-8")
    if len(data) > MAX_LINE_BYTES:
        text = data[:MAX_LINE_BYTES].decode("utf-8", errors="ignore")  # never split a character
    return text


def split_lines(data: bytes) -> list[bytes]:
    """Lines of a byte range; the range ends with a newline except for a cut over-long line."""
    parts = data.split(b"\n")
    return parts[:-1] if data.endswith(b"\n") else parts


@dataclass
class State:
    file_id: str = ""  # identity of the file being read (changes on rotation)
    gen: int = 0  # bumped when the same file is truncated
    offset: int = 0  # byte position of the first line not yet acknowledged
    line: int = 0  # line number (0-based) at that position
    pending: dict[str, Any] | None = None  # the batch being sent, written before sending

    @classmethod
    def load(cls, path: Path) -> State:
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(**{k: data[k] for k in ("file_id", "gen", "offset", "line", "pending")})

    def save(self, path: Path) -> None:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(self.__dict__), encoding="utf-8")
        os.replace(tmp, path)  # atomic: a crash leaves the old or the new state, never half


@dataclass
class Tailer:
    file: Path
    source: str
    client: httpx.Client
    state_path: Path
    batch: int = 500
    flush_seconds: float = 2.0
    from_end: bool = False
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    log: Callable[[str], None] = print
    state: State = field(init=False)
    # Lines read but not yet sent: (line number, start byte, end byte, text or None for blank)
    _buf: list[tuple[int, int, int, str | None]] = field(default_factory=list, init=False)
    _buf_since: float | None = field(default=None, init=False)
    _buf_bytes: int = field(default=0, init=False)
    _read_to: int = field(default=0, init=False)  # bytes read so far (>= state.offset)
    sent_lines: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.batch = max(1, min(self.batch, MAX_EVENTS))
        self.state = State.load(self.state_path)
        self._read_to = self.state.offset

    # ---- file identity ---------------------------------------------------------------------
    def _check_file(self) -> os.stat_result | None:
        try:
            st = self.file.stat()
        except FileNotFoundError:
            return None
        file_id = f"{st.st_dev:x}-{st.st_ino:x}"
        s = self.state
        if s.file_id == "":  # first time this file is seen
            s.file_id = file_id
            if self.from_end:
                s.offset, s.line = st.st_size, self._count_lines(st.st_size)
            self._restart_at(s.offset, s.line)
            s.save(self.state_path)
        elif s.file_id != file_id:  # rotated: a different file now has this name
            self.log(f"file replaced (rotation): reading {self.file.name} from the top")
            s.file_id, s.gen, s.pending = file_id, 0, None
            self._restart_at(0, 0)
            s.save(self.state_path)
        elif st.st_size < s.offset:  # same file, cut shorter
            self.log(f"file truncated: reading {self.file.name} from the top")
            s.gen += 1
            s.pending = None
            self._restart_at(0, 0)
            s.save(self.state_path)
        return st

    def _count_lines(self, upto: int) -> int:
        n = 0
        with self.file.open("rb") as fh:
            while upto > 0 and (data := fh.read(min(READ_CHUNK, upto))):
                n += data.count(b"\n")
                upto -= len(data)
        return n

    def _restart_at(self, offset: int, line: int) -> None:
        self.state.offset, self.state.line = offset, line
        self._buf.clear()
        self._buf_since, self._buf_bytes, self._read_to = None, 0, offset

    # ---- reading ---------------------------------------------------------------------------
    def _read_new(self, size: int) -> None:
        """Append the complete lines between _read_to and the end of the file to the buffer."""
        if size <= self._read_to:
            return
        with self.file.open("rb") as fh:
            fh.seek(self._read_to)
            data = fh.read(min(READ_CHUNK, size - self._read_to))
        end = data.rfind(b"\n") + 1  # bytes up to and including the last newline
        if end == 0:  # no complete line yet
            if len(data) < READ_CHUNK:
                return
            end = len(data)  # one "line" longer than a whole read: send this part as a line
        pos = rel = 0
        line_no = self.state.line + len(self._buf)
        for raw in split_lines(data[:end]):
            pos, rel = rel, rel + len(raw)
            if rel < end:
                rel += 1  # the newline after the line
            text = clean_line(raw)
            item = (
                line_no,
                self._read_to + pos,
                self._read_to + rel,
                text if text.strip() else None,
            )
            self._buf.append(item)
            self._buf_bytes += len(text.encode("utf-8")) + 64  # line + JSON overhead
            line_no += 1
        pos = self._read_to + rel
        if self._buf_since is None and self._buf:
            self._buf_since = self.clock()
        self._read_to = pos

    # ---- sending ---------------------------------------------------------------------------
    def _key(self, first: int, count: int) -> str:
        return f"{self.state.file_id}.{self.state.gen}.{first}.{count}"

    def _take_batch(self) -> list[tuple[int, int, int, str | None]]:
        out: list[tuple[int, int, int, str | None]] = []
        size = 0
        for item in self._buf:
            cost = (len(item[3].encode("utf-8")) + 64) if item[3] is not None else 0
            if out and (len(out) >= self.batch or size + cost > BODY_BUDGET):
                break
            out.append(item)
            size += cost
        return out

    def _send_pending(self) -> None:
        """Send state.pending until the API acknowledges it, then move the saved place on."""
        p = self.state.pending
        assert p is not None
        with self.file.open("rb") as fh:
            fh.seek(p["start"])
            data = fh.read(p["end"] - p["start"])
        lines = [clean_line(r) for r in split_lines(data)]
        events = [{"ts": p["ts"], "line": ln} for ln in lines if ln.strip()]
        if events:
            body = {"source": self.source, "idempotency_key": p["key"], "events": events}
            self._post(body)
        self.sent_lines += len(events)
        s = self.state
        s.offset, s.line, s.pending = p["end"], p["first"] + p["count"], None
        s.save(self.state_path)

    def _post(self, body: dict[str, Any]) -> None:
        pause = 2.0
        while True:
            try:
                resp = self.client.post("/v1/ingest", json=body)
            except httpx.TransportError as exc:
                self.log(f"API not reachable ({type(exc).__name__}); retrying in {pause:.0f} s")
                self.sleep(pause)
                pause = min(pause * 2, 60.0)
                continue
            if resp.status_code == 202:
                return
            if resp.status_code == 409:
                # Same key, other content: only possible if the state file was lost and the batch
                # boundaries differ from the first run's. The key's lines were stored before.
                self.log(f"batch {body['idempotency_key']} was already stored earlier (HTTP 409)")
                return
            if resp.status_code == 429:
                wait = float(resp.headers.get("Retry-After", "5") or 5)
                self.log(f"rate limited (HTTP 429); waiting {wait:.0f} s")
                self.sleep(wait)
                continue
            if resp.status_code >= 500:
                self.log(f"API error HTTP {resp.status_code}; retrying in {pause:.0f} s")
                self.sleep(pause)
                pause = min(pause * 2, 60.0)
                continue
            raise Fatal(f"HTTP {resp.status_code}: {resp.text[:300]}")

    def step(self, final: bool = False) -> int:
        """One poll: finish a pending batch, read new lines, send the batches that are due.

        Returns the number of events sent. ``final`` sends every buffered line now (--once)."""
        before = self.sent_lines
        if self.state.pending is not None and self.file.exists():  # a run stopped mid-send
            self._send_pending()
            self._restart_at(self.state.offset, self.state.line)
        st = self._check_file()
        if st is None:
            return 0
        self._read_new(st.st_size)
        while self._buf:
            due = (
                final
                or len(self._buf) >= self.batch
                or self._buf_bytes >= BODY_BUDGET
                or (
                    self._buf_since is not None
                    and self.clock() - self._buf_since >= self.flush_seconds
                )
            )
            if not due:
                break
            chunk = self._take_batch()
            first, count = chunk[0][0], len(chunk)
            self.state.pending = {
                "key": self._key(first, count),
                "first": first,
                "count": count,
                "start": chunk[0][1],
                "end": chunk[-1][2],
                "ts": datetime.now(UTC).isoformat(),
            }
            self.state.save(self.state_path)  # write-ahead: a crash after this resends it as is
            self._send_pending()
            del self._buf[:count]
            self._buf_bytes = sum(
                len(t.encode("utf-8")) + 64 for _, _, _, t in self._buf if t is not None
            )
            self._buf_since = self.clock() if self._buf else None
            if final and self._read_to < st.st_size:
                self._read_new(st.st_size)  # a file larger than one read chunk
        return self.sent_lines - before


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--file", required=True, type=Path, help="log file to follow")
    ap.add_argument("--source", required=True, help="name for this log stream, e.g. web-1")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--key", default=os.environ.get("LOGSENTINEL_API_KEY"))
    ap.add_argument("--batch", type=int, default=500, help="lines per batch (max 1000)")
    ap.add_argument("--flush-seconds", type=float, default=2.0)
    ap.add_argument("--poll", type=float, default=1.0, help="seconds between file checks")
    ap.add_argument("--state", type=Path, help="state file (default: <file>.tailsend.json)")
    ap.add_argument("--from-end", action="store_true", help="skip lines already in a new file")
    ap.add_argument("--once", action="store_true", help="send what is there now, then exit")
    args = ap.parse_args(argv)
    if not args.key:
        print("error: pass --key or set LOGSENTINEL_API_KEY", file=sys.stderr)
        return 2
    state = args.state or args.file.with_name(args.file.name + ".tailsend.json")
    with httpx.Client(base_url=args.url, headers={"X-API-Key": args.key}, timeout=30) as client:
        t = Tailer(args.file, args.source, client, state, batch=args.batch,
                   flush_seconds=args.flush_seconds, from_end=args.from_end)  # fmt: skip
        try:
            if args.once:
                n = t.step(final=True)
                print(f"sent {n:,} lines from {args.file.name} as {args.source!r}")
                return 0
            print(f"following {args.file.name} as {args.source!r} (Ctrl+C to stop)")
            while True:
                n = t.step()
                if n:
                    print(f"sent {n:,} lines (total {t.sent_lines:,})", flush=True)
                time.sleep(args.poll)
        except Fatal as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print(f"stopped; {t.sent_lines:,} lines sent this run, place saved in {state.name}")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
