"""Chaos test (P1 scenarios 3 and 4): break the LLM path in the middle of an analysis, then check.

    python scripts/chaos_llm.py --mode ollama-stop   # (3) Ollama becomes unreachable mid-analysis
    python scripts/chaos_llm.py --mode worker-kill   # (4) analysis worker killed mid-LLM-call

Needs the Compose stack (db, redis), Ollama on the host and the Week 13 benchmark bundles in
data/benchmark/runs (dev runs 1-2 are used; each run of this script analyses new incidents). The
analysis worker runs on the host as a child process (``python -m app.workers.main --analysis
--simple``); the stack's own worker serves only the ingest queue.

ollama-stop: Ollama itself is NOT stopped (other programs may be using it). The worker reaches it
through a small TCP relay owned by this script, and the relay is closed while DETECTIVE runs. That
is exactly what a client sees when Ollama stops: the open connection is reset and new ones are
refused. Expected: the incident ends FALLBACK with llm_status "unavailable" (no invented cause),
the worker survives, and with the relay back a new incident is analysed to DONE with no manual
step.

worker-kill: the worker process is killed (no clean shutdown) while DETECTIVE runs. Expected: the
incident stays "analysing" until it is stale (``STALE_S``); a new worker's incident sweeper then
re-enqueues it and the claim lets the new job take it over, ending DONE or FALLBACK without manual
repair. Time to recover is therefore about STALE_S plus one sweep interval.

Result: reports/reliability/chaos_llm_<mode>.json (worker output stays in a temporary folder).
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

from app.db.session import get_sessionmaker  # noqa: E402
from app.orchestrator.jobs import STALE_S, create_incident, enqueue_analysis  # noqa: E402
from app.schemas import EvidenceBundle  # noqa: E402

RUNS = ROOT / "data" / "benchmark" / "runs"
OUT = ROOT / "reports" / "reliability"


class Relay:
    """A TCP relay 127.0.0.1:<port> -> upstream. ``close()`` drops every open connection."""

    def __init__(self, upstream: tuple[str, int]) -> None:
        self.upstream = upstream
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.socks: list[socket.socket] = []
        self.lock = threading.Lock()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return  # closed
            try:
                up = socket.create_connection(self.upstream, timeout=10)
                up.settimeout(None)
            except OSError:
                client.close()
                continue
            with self.lock:
                self.socks += [client, up]
            for a, b in ((client, up), (up, client)):
                threading.Thread(target=self._pump, args=(a, b), daemon=True).start()

    @staticmethod
    def _pump(src: socket.socket, dst: socket.socket) -> None:
        try:
            while data := src.recv(65536):
                dst.sendall(data)
        except OSError:
            pass
        finally:
            for s in (src, dst):
                try:
                    s.close()
                except OSError:
                    pass

    def close(self) -> None:
        self.server.close()
        with self.lock:
            for s in self.socks:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                s.close()


def new_incident(sessions) -> str:  # type: ignore[no-untyped-def]
    """Create the next dev-split benchmark incident that is not in the database yet; enqueue it."""
    for d in sorted(RUNS.glob("*-r*")):
        if int(d.name.rsplit("-r", 1)[1]) not in (1, 2) or not (d / "bundle.json").exists():
            continue
        b = json.loads((d / "bundle.json").read_text(encoding="utf-8"))
        bundle = EvidenceBundle.model_validate(b["bundle"])
        with sessions() as db:
            created = create_incident(db, bundle, f"chaos:{d.name}", b["max_score"])
            db.commit()
        if created:
            enqueue_analysis(bundle.incident_id)
            return bundle.incident_id
    raise SystemExit("no unused dev bundle left (reset the incidents table of this stack)")


def state(sessions, incident_id: str) -> dict:  # type: ignore[no-untyped-def]
    with sessions() as db:
        row = db.execute(
            text("SELECT status, llm_status, analysis_ms FROM incidents WHERE id = :i"),
            {"i": incident_id},
        ).first()
        trace = db.scalars(
            text("SELECT to_state FROM incident_events WHERE incident_id = :i ORDER BY seq"),
            {"i": incident_id},
        ).all()
        calls = db.execute(
            text("SELECT role, ok, error FROM llm_calls WHERE incident_id = :i ORDER BY id"),
            {"i": incident_id},
        ).all()
    return {
        "status": row[0],
        "llm_status": row[1],
        "analysis_ms": row[2],
        "trace": list(trace),
        "llm_calls": [{"role": r, "ok": ok, "error": e} for r, ok, e in calls],
    }


def wait_for(pred, timeout: float, every: float = 2.0) -> bool:  # type: ignore[no-untyped-def]
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(every)
    return False


def worker(log_dir: Path, name: str, ollama: str | None, burst: bool) -> subprocess.Popen:
    env = dict(os.environ)
    if ollama:
        env["OLLAMA_API_BASE"] = ollama
    args = [sys.executable, "-m", "app.workers.main", "--analysis", "--simple"]
    log = (log_dir / f"{name}.log").open("w", encoding="utf-8")
    return subprocess.Popen(
        args + (["--burst"] if burst else []), cwd=ROOT, env=env, stdout=log, stderr=log
    )


def ollama_stop(sessions, log_dir: Path, upstream: tuple[str, int]) -> dict:  # type: ignore[no-untyped-def]
    relay = Relay(upstream)
    inc = new_incident(sessions)
    t0 = time.time()
    w = worker(log_dir, "worker_ollama_stop", f"http://127.0.0.1:{relay.port}", burst=True)
    if not wait_for(lambda: "ANALYSE" in state(sessions, inc)["trace"], 900):
        w.kill()
        raise SystemExit("DETECTIVE never started")
    time.sleep(5)  # inside the DETECTIVE call
    t_break = time.time()
    relay.close()
    w.wait(timeout=1800)
    t_end = time.time()
    broken = state(sessions, inc)
    # recovery: Ollama reachable again (a new relay), a new incident, no manual repair
    relay2 = Relay(upstream)
    inc2 = new_incident(sessions)
    w2 = worker(log_dir, "worker_recovery", f"http://127.0.0.1:{relay2.port}", burst=True)
    w2.wait(timeout=3600)
    relay2.close()
    return {
        "incident": inc,
        "ollama_cut_after_s": round(t_break - t0, 1),
        "final_after_cut_s": round(t_end - t_break, 1),
        "worker_exit": w.returncode,
        "outcome": broken,
        "recovery_incident": inc2,
        "recovery_outcome": state(sessions, inc2),
        "recovery_worker_exit": w2.returncode,
    }


def worker_kill(sessions, log_dir: Path) -> dict:  # type: ignore[no-untyped-def]
    inc = new_incident(sessions)
    t0 = time.time()
    w = worker(log_dir, "worker_killed", None, burst=False)
    if not wait_for(lambda: "ANALYSE" in state(sessions, inc)["trace"], 900):
        w.kill()
        raise SystemExit("DETECTIVE never started")
    time.sleep(5)
    w.kill()  # no clean shutdown (TerminateProcess on Windows, SIGKILL elsewhere)
    w.wait()
    t_kill = time.time()
    after_kill = state(sessions, inc)
    w2 = worker(log_dir, "worker_after_kill", None, burst=False)
    first_new: list[float] = []
    n_events = len(after_kill["trace"])

    def finished() -> bool:
        s = state(sessions, inc)
        if not first_new and len(s["trace"]) > n_events:
            first_new.append(time.time())
        return s["status"] in ("done", "fallback")

    ok = wait_for(finished, STALE_S + 1800, every=10)
    t_end = time.time()
    w2.kill()
    w2.wait()
    return {
        "incident": inc,
        "killed_after_s": round(t_kill - t0, 1),
        "state_after_kill": after_kill,
        "stale_s": STALE_S,
        "resumed_after_kill_s": round(first_new[0] - t_kill, 1) if first_new else None,
        "final_after_kill_s": round(t_end - t_kill, 1),
        "finished": ok,
        "outcome": state(sessions, inc),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--mode", choices=["ollama-stop", "worker-kill"], required=True)
    ap.add_argument("--ollama", default="127.0.0.1:11434", help="host:port of the real Ollama")
    args = ap.parse_args(argv)
    host, _, port = args.ollama.partition(":")
    sessions = get_sessionmaker()
    # ignore_cleanup_errors: on Windows a killed worker's log handle is released a moment after
    # the process exits, and a failed rmtree must not throw away a 45-minute result
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        log_dir = Path(tmp)
        started = datetime.now(UTC).isoformat(timespec="seconds")
        if args.mode == "ollama-stop":
            res = ollama_stop(sessions, log_dir, (host, int(port)))
        else:
            res = worker_kill(sessions, log_dir)
        tails = {p.stem: p.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
                 for p in sorted(log_dir.glob("*.log"))}  # fmt: skip
    res = {"mode": args.mode, "started": started, **res, "worker_log_tails": tails}
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"chaos_llm_{args.mode}.json"
    out.write_text(json.dumps(res, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "worker_log_tails"}, indent=1,
                     default=str))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
