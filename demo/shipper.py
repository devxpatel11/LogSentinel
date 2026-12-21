"""Log shipper (N0): tail the demo shop's log file and POST it to LogSentinel's /v1/ingest.

    python demo/shipper.py --file <DEMO_LOG_DIR>/app.1.log --file <DEMO_LOG_DIR>/app.8.log \
        --source demo                                                             # follow
    (the shop writes one file per process, app.<pid>.log; each file has its own offset)
    python demo/shipper.py --file run.log --source demo-run07 --once              # one file

* Incremental: remembers the byte offset in ``<file>.offset`` and continues from there after a
  restart; only complete lines (ending in a newline) are sent.
* Batches of at most ``--batch`` lines (default 500), sent when full or every ``--flush`` s.
* Idempotency: the key is derived from (source, file identity, first and last byte offset), so
  a retried or replayed batch is accepted once (the API answers the original batch id).
* Retries: connection errors, 429 and 5xx are retried with exponential backoff and jitter
  (1 s, 2 s, 4 s ... capped at 30 s); a 4xx other than 429 is a bug and stops the shipper.
* Each event gets the timestamp written at the start of its line (container clock, UTC); a
  continuation line (traceback) takes the previous line's timestamp.
API key: environment variable ``LOGSENTINEL_API_KEY`` (never on the command line or in code).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

TS_FORMAT = "%Y-%m-%d %H:%M:%S.%f"


class FatalShipError(RuntimeError):
    pass


def parse_ts(line: str, previous: datetime | None) -> datetime:
    try:
        return datetime.strptime(line[:23], TS_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return previous or datetime.now(UTC)


def batch_key(source: str, file_id: str, start: int, end: int) -> str:
    return hashlib.sha256(f"{source}|{file_id}|{start}|{end}".encode()).hexdigest()[:64]


def post_with_retry(client: httpx.Client, payload: dict, max_tries: int = 8) -> dict:
    delay = 1.0
    for attempt in range(1, max_tries + 1):
        try:
            r = client.post("/v1/ingest", json=payload)
            if r.status_code in (200, 201, 202):
                return r.json()
            if r.status_code != 429 and r.status_code < 500:
                raise FatalShipError(f"ingest rejected: {r.status_code} {r.text[:300]}")
            reason = f"HTTP {r.status_code}"
        except httpx.HTTPError as exc:
            reason = type(exc).__name__
        if attempt == max_tries:
            break
        sleep = min(30.0, delay) * (0.5 + random.random() / 2)
        print(f"shipper: {reason}, retry {attempt} in {sleep:.1f} s", file=sys.stderr, flush=True)
        time.sleep(sleep)
        delay *= 2
    raise RuntimeError(f"ingest failed after {max_tries} attempts ({reason})")


class Shipper:
    def __init__(self, path: Path, source: str, client: httpx.Client, batch: int = 500,
                 offset_file: Path | None = None) -> None:  # fmt: skip
        self.path, self.source, self.client, self.batch = path, source, client, batch
        self.offset_file = offset_file or path.with_name(path.name + ".offset")
        self.offset = int(self.offset_file.read_text()) if self.offset_file.exists() else 0
        self.last_ts: datetime | None = None
        self.sent_lines = 0
        self.batches = 0

    def file_id(self) -> str:
        st = self.path.stat()
        return f"{self.path.name}:{st.st_ino or 0}:{st.st_ctime_ns}"

    def read_complete_lines(self) -> list[tuple[int, int, str]]:
        """(start, end, text) for every complete line after the saved offset."""
        if not self.path.exists():
            return []
        if self.path.stat().st_size < self.offset:  # truncated or replaced: start again
            self.offset = 0
        out = []
        with self.path.open("rb") as fh:
            fh.seek(self.offset)
            pos = self.offset
            for raw in fh:
                if not raw.endswith(b"\n"):
                    break  # partial line still being written
                text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if text.strip():
                    out.append((pos, pos + len(raw), text))
                pos += len(raw)
        return out

    def ship_once(self) -> int:
        lines = self.read_complete_lines()
        fid = self.file_id() if lines else ""
        for i in range(0, len(lines), self.batch):
            chunk = lines[i : i + self.batch]
            events = []
            for _, _, text in chunk:
                self.last_ts = parse_ts(text, self.last_ts)
                events.append({"ts": self.last_ts.isoformat(), "line": text[:8000]})
            payload = {
                "source": self.source,
                "idempotency_key": batch_key(self.source, fid, chunk[0][0], chunk[-1][1]),
                "events": events,
            }
            post_with_retry(self.client, payload)
            self.offset = chunk[-1][1]
            self.offset_file.write_text(str(self.offset))
            self.sent_lines += len(chunk)
            self.batches += 1
        return len(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--file", type=Path, required=True, action="append", help="repeatable")
    ap.add_argument("--source", default="demo")
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--batch", type=int, default=500)
    ap.add_argument("--flush", type=float, default=2.0, help="seconds between reads")
    ap.add_argument("--once", action="store_true", help="ship what is there and exit")
    args = ap.parse_args(argv)
    key = os.environ.get("LOGSENTINEL_API_KEY")
    if not key:
        print("set LOGSENTINEL_API_KEY", file=sys.stderr)
        return 2
    with httpx.Client(base_url=args.api, headers={"X-API-Key": key}, timeout=30.0) as client:
        shippers = [Shipper(f, args.source, client, args.batch) for f in args.file]
        while True:
            for shipper in shippers:
                shipper.ship_once()
            if args.once:
                break
            time.sleep(args.flush)
    for s in shippers:
        print(f"shipper: {s.path.name}: {s.sent_lines} lines in {s.batches} batches", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
