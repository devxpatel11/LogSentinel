"""Eight reversible fault injectors for the demo stack (N1). Never touch anything outside the
Compose project ``lsdemo``; every fault has a cleanup that restores health.

    python demo/faults.py list
    python demo/faults.py run <fault_id> [--hold 180] [--out gt.json]   # inject, hold, clean up
    python demo/faults.py cleanup <fault_id>                             # cleanup only

Each injector records ground truth ``{fault_id, category, start, end, expected_cause}`` (UTC,
ISO 8601). ``start`` is taken right before the injecting command is issued (some faults act
within milliseconds, e.g. the first OOM kill came 6 ms after ``docker update``), ``injected``
right after it returned, ``end`` right before cleanup begins. Method notes (checked against
the cited documentation, see docs/BENCHMARK.md):

 1 db_down        ``docker compose stop pg`` (the container really stops; Postgres's image uses
                  STOPSIGNAL SIGINT = fast shutdown). The shop reaches it through toxiproxy, so
                  the name still resolves and the symptom is a closed / refused connection.
                  Cleanup: ``start pg`` (tmpfs data is re-created from init.sql).
 2 cpu_stress     4 busy-loop processes inside the app container, which is limited to 1 CPU
                  (Docker resource constraints). They exit by themselves after the hold time;
                  cleanup also kills them by their marker.
 3 oom            ``docker update --memory 150m --memory-swap 150m`` on the app container: below
                  its working set, so the kernel OOM-kills a worker; uvicorn restarts it and it is
                  killed again. Cleanup: back to 512m.
 4 net_delay      toxiproxy ``latency`` toxic (400 ms +- 50 ms, server -> shop direction) on the
                  app -> Postgres path. Used instead of tc-netem, which needs NET_ADMIN and
                  iproute2 in the container; the symptom (slow database round trips) is the same.
                  Not 1,000 ms: a Postgres connect waits for about four server messages, so 1 s
                  each exceeded the shop's 3 s connect timeout and the fault looked exactly like
                  db_down in the N1 hand test. Cleanup: delete the toxic.
 5 disk_full      fill Postgres's 160 MB data tmpfs with a file until "No space left on device".
                  Cleanup: delete the file; restart pg if it did not recover.
 6 bad_config     re-create the app with DB_HOST=pg-primary (a host that does not exist), the
                  classic wrong-setting deploy. Cleanup: re-create with the default host.
 7 dep_5xx        create /tmp/fail in the pricing stub, which then answers HTTP 503.
                  Cleanup: remove the file.
 8 pool_exhaust   a session holds ACCESS EXCLUSIVE on table ``items`` for the hold time, so every
                  item query waits until the 5 s statement timeout while holding a connection of
                  the shop's small pool (5 + 5, 3 s checkout timeout). The database itself stays
                  up. Cleanup: terminate that session.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx

DEMO = Path(__file__).resolve().parent
PROJECT = "lsdemo"
TOXI = "http://127.0.0.1:8474"
APP_HEALTH = "http://127.0.0.1:8081/health"
BURNER_MARK = "lsdemo-burner"
ENV: dict[str, str] = {}  # extra Compose variables for every call (run_all sets DEMO_LOG_DIR)


def compose(*args: str, env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["docker", "compose", "-p", PROJECT, "-f", str(DEMO / "docker-compose.yml"), *args]
    # Docker's progress output is UTF-8; the Windows default code page (cp1252) cannot decode it
    return subprocess.run(cmd, check=check, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env={**os.environ, **ENV, **(env or {})})  # fmt: skip


def container(service: str) -> str:
    out = compose("ps", "-q", service).stdout.strip()
    if not out:
        raise RuntimeError(f"service {service} is not running")
    return out.splitlines()[0]


def dexec(
    service: str, *args: str, detach: bool = False, check: bool = True, user: str | None = None
):
    cmd = ["docker", "exec"] + (["-d"] if detach else []) + (["-u", user] if user else [])
    return subprocess.run(
        cmd + [container(service), *args],
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def wait_healthy(timeout: float = 120.0) -> float:
    """Seconds until the shop answers /health and /items again (used after every cleanup)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            if (
                httpx.get(APP_HEALTH, timeout=2).status_code == 200
                and httpx.get(APP_HEALTH.replace("/health", "/items"), timeout=5).status_code == 200
            ):
                return round(time.monotonic() - t0, 1)
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise RuntimeError("demo stack did not become healthy after cleanup")


@dataclass(frozen=True)
class Fault:
    fault_id: str
    category: str
    expected_cause: str
    keywords: tuple[tuple[str, ...], ...]  # rubric: every group must match (any word in a group)

    def matches(self, cause: str) -> bool:
        """Keyword rubric (N2, written before any run): case-insensitive substring match."""
        text = cause.lower()
        return all(any(k in text for k in group) for group in self.keywords)


FAULTS: dict[str, Fault] = {f.fault_id: f for f in [
    Fault("db_down", "dependency_failure",
          "The PostgreSQL database server was stopped, so the shop's database connections were "
          "closed or refused.",
          (("database", "postgres", "db"), ("stop", "down", "unavailable", "shut", "not running",
                                             "terminat", "closed", "refus", "crash"))),
    Fault("cpu_stress", "resource_exhaustion",
          "CPU starvation in the app container (CPU-bound processes using its 1-CPU limit) made "
          "every request slow.",
          (("cpu", "processor", "compute", "throttl"),)),
    Fault("oom", "resource_exhaustion",
          "The app container's memory limit was lowered below its working set, so the kernel "
          "OOM-killed the worker processes repeatedly.",
          (("memory", "oom", "out of memory"),)),
    Fault("net_delay", "network",
          "Added network latency on the path between the shop and PostgreSQL made database "
          "round trips slow.",
          (("latency", "delay", "slow network", "network", "round trip", "round-trip"),)),
    Fault("disk_full", "storage",
          "The filesystem holding PostgreSQL's data ran out of space, so writes failed.",
          (("disk", "space", "full", "storage", "filesystem", "enospc"),)),
    Fault("bad_config", "configuration",
          "The shop was deployed with a wrong database host setting (pg-primary does not exist).",
          (("config", "setting", "host", "hostname", "pg-primary", "environment", "dns",
            "resolve"),)),
    Fault("dep_5xx", "dependency_failure",
          "The pricing service the shop calls returned HTTP 503 errors.",
          (("pricing",), ("503", "5xx", "unavailable", "error", "fail"))),
    Fault("pool_exhaust", "resource_exhaustion",
          "The shop's small database connection pool was exhausted because item queries were "
          "blocked by a long-running transaction holding a table lock.",
          (("pool",), ("exhaust", "limit", "lock", "block", "slow", "timeout", "timed out",
                       "wait", "ran out", "saturat", "starv"))),
]}  # fmt: skip


# ---- inject / cleanup ---------------------------------------------------------------------------
def inject(fault_id: str, hold: int) -> None:
    if fault_id == "db_down":
        compose("stop", "pg")
    elif fault_id == "cpu_stress":
        code = f"import time\nt=time.time()+{hold + 30}\nwhile time.time()<t: pass  # {BURNER_MARK}"
        for _ in range(4):
            dexec("app", "python", "-c", code, detach=True)
    elif fault_id == "oom":
        subprocess.run(["docker", "update", "--memory", "150m", "--memory-swap", "150m",
                        container("app")], check=True, capture_output=True)  # fmt: skip
    elif fault_id == "net_delay":
        r = httpx.post(f"{TOXI}/proxies/pg/toxics", json={
            "name": "delay", "type": "latency", "stream": "downstream", "toxicity": 1.0,
            "attributes": {"latency": 400, "jitter": 50}}, timeout=10)  # fmt: skip
        r.raise_for_status()
    elif fault_id == "disk_full":
        dexec("pg", "sh", "-c", "dd if=/dev/zero of=/var/lib/postgresql/data/lsdemo_filler "
              "bs=1M count=400 2>/dev/null; sync", check=False)  # fmt: skip
    elif fault_id == "bad_config":
        compose(
            "up", "-d", "--no-deps", "--force-recreate", "app", env={"SHOP_DB_HOST": "pg-primary"}
        )
    elif fault_id == "dep_5xx":
        dexec("pricing", "touch", "/tmp/fail")
    elif fault_id == "pool_exhaust":
        sql = (f"BEGIN; LOCK TABLE items IN ACCESS EXCLUSIVE MODE; SELECT pg_sleep({hold}); "
               "COMMIT; -- lsdemo-lock")  # fmt: skip
        dexec("pg", "psql", "-U", "shop", "-d", "shop", "-c", sql, detach=True)
    else:
        raise KeyError(fault_id)


def cleanup(fault_id: str) -> None:
    if fault_id == "db_down":
        compose("start", "pg")
    elif fault_id == "cpu_stress":
        kill = (
            "import os,signal\nfor p in os.listdir('/proc'):\n if p.isdigit():\n  try:\n"
            f"   c=open(f'/proc/{{p}}/cmdline','rb').read()\n   if b'{BURNER_MARK}' in c and "
            "int(p)!=os.getpid(): os.kill(int(p),signal.SIGKILL)\n  except Exception: pass"
        )
        dexec("app", "python", "-c", kill, check=False)
    elif fault_id == "oom":
        subprocess.run(["docker", "update", "--memory", "512m", "--memory-swap", "512m",
                        container("app")], check=True, capture_output=True)  # fmt: skip
    elif fault_id == "net_delay":
        httpx.delete(f"{TOXI}/proxies/pg/toxics/delay", timeout=10)
    elif fault_id == "disk_full":
        dexec("pg", "rm", "-f", "/var/lib/postgresql/data/lsdemo_filler", check=False)
        if dexec("pg", "pg_isready", "-U", "shop", check=False).returncode != 0:
            compose("restart", "pg")
    elif fault_id == "bad_config":
        compose("up", "-d", "--no-deps", "--force-recreate", "app")
    elif fault_id == "dep_5xx":
        dexec("pricing", "rm", "-f", "/tmp/fail")
    elif fault_id == "pool_exhaust":
        dexec(
            "pg",
            "psql",
            "-U",
            "shop",
            "-d",
            "shop",
            "-c",
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE query LIKE '%lsdemo-lock%' AND pid <> pg_backend_pid();",
            check=False,
        )
    else:
        raise KeyError(fault_id)


def run(fault_id: str, hold: int = 180) -> dict:
    f = FAULTS[fault_id]
    start = now()
    inject(fault_id, hold)
    injected = now()
    time.sleep(hold)
    end = now()
    cleanup(fault_id)
    healthy_after = wait_healthy()
    return {"fault_id": f.fault_id, "category": f.category, "start": start, "injected": injected,
            "end": end, "expected_cause": f.expected_cause, "hold_s": hold,
            "healthy_after_cleanup_s": healthy_after}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("fault", choices=sorted(FAULTS))
    r.add_argument("--hold", type=int, default=180)
    r.add_argument("--out", type=Path)
    c = sub.add_parser("cleanup")
    c.add_argument("fault", choices=sorted(FAULTS))
    args = ap.parse_args(argv)
    if args.cmd == "list":
        for f in FAULTS.values():
            print(f"{f.fault_id:<13} {f.category:<20} {f.expected_cause}")
    elif args.cmd == "cleanup":
        cleanup(args.fault)
        print(f"cleaned up; healthy after {wait_healthy()} s")
    else:
        gt = run(args.fault, args.hold)
        text = json.dumps(gt, indent=2)
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
