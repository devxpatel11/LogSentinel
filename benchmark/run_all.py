"""Run the fault-injection benchmark (N2): reset, normal traffic, fault, recovery, save.

    python benchmark/run_all.py --healthy 3600            # healthy reference (60 min) first
    python benchmark/run_all.py --faults all --runs 5     # 8 faults x 5 runs = 40 incidents

Per unit (fault x run), in a fresh stack every time:
  1. reset: ``docker compose down`` then ``up -d`` (Postgres data is a tmpfs, so the database is
     re-seeded); every shop process writes its own file data/benchmark/runs/<fault>-r<run>/
     app.<pid>.log, and the shop container's Docker events (oom, die with exit code, start) are
     recorded from here on, as a log collector on a container platform would;
  2. normal traffic for 300 s plus a random offset of 0-60 s (seeded per unit), so faults do
     not always start at the same point of a window;
  3. inject, hold 180 s, clean up, wait until healthy (demo/faults.py);
  4. 60 s of recovery traffic, then stop the load generator and the shop; the per-process files
     and the container events are merged by timestamp into app.log (the raw files are kept in
     parts/);
  5. ground truth ``gt.json`` (+ run number and split) is written next to the log.
Fault order is shuffled within each run (seeded), so a fault is not always run in the same
state of the machine. Units whose gt.json exists are skipped (the run can be resumed).
Split (fixed before any evaluation, benchmark/SPLIT.md): runs 1-2 dev, runs 3-5 test.
Afterwards: data/benchmark/SHA256SUMS lists every app.log and gt.json (``sha256sum -c``).
Detection, bundles and scoring are separate steps (benchmark/detect.py, score.py, ablate.py).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))

import faults  # noqa: E402

DATA = (ROOT / "data" / "benchmark").resolve()
RUNS = DATA / "runs"
DEV_RUNS = {1, 2}


def split_of(run: int) -> str:
    return "dev" if run in DEV_RUNS else "test"


TS_LINE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} ")
APP_CONTAINER = f"{faults.PROJECT}-app-1"


class ContainerEvents:
    """``docker events`` for the shop container only: oom, die (with exit code) and start. The
    container's own processes cannot log that the kernel killed them; a platform log collector
    (Docker events, Kubernetes events) records it, so the benchmark log does too."""

    def __init__(self, log_dir: Path) -> None:
        cmd = ["docker", "events", "--format", "{{json .}}", "--filter", "type=container",
               "--filter", f"container={APP_CONTAINER}"]  # fmt: skip
        for event in ("oom", "die", "start"):
            cmd += ["--filter", f"event={event}"]
        # to a file, not a pipe: each event is ~1.5 KB of JSON and a pipe nobody reads until the
        # end fills after a few events and blocks the CLI (the N1 hand test lost 17 of 20 ooms)
        self.raw = log_dir / "docker_events.jsonl"
        self.out = self.raw.open("w", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, stdout=self.out, stderr=subprocess.DEVNULL)

    def stop(self) -> list[str]:
        time.sleep(2)  # let the CLI write the last events
        self.proc.terminate()
        self.proc.wait(timeout=30)
        self.out.close()
        text = self.raw.read_text(encoding="utf-8", errors="replace")
        self.raw.unlink()  # raw JSON carries host paths in Compose labels; the lines are kept
        return [event_line(json.loads(x)) for x in text.splitlines() if x.strip().startswith("{")]


def event_line(e: dict) -> str:
    """One Docker event as a log line in the shop's format (UTC, like the shop's clock)."""
    ts = datetime.fromtimestamp(int(e["timeNano"]) / 1e9, UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
    attrs = (e.get("Actor") or {}).get("Attributes") or {}
    name, action = attrs.get("name", APP_CONTAINER), e.get("Action") or e.get("status")
    level, msg = "INFO", f"container {name} event={action}"
    if action == "oom":
        level = "ERROR"
    elif action == "die":
        code = attrs.get("exitCode", "?")
        level = "INFO" if code == "0" else "ERROR"
        msg += f" exitCode={code}"
    return f"{ts[:23]} {level} docker.events: {msg}"


def records(text: str) -> list[str]:
    """Split a log into records: a line starting with a timestamp plus any continuation lines."""
    out: list[str] = []
    for line in text.splitlines():
        if TS_LINE.match(line) or not out:
            out.append(line)
        else:
            out[-1] += "\n" + line
    return out


def merge_logs(log_dir: Path, events: list[str]) -> int:
    """Merge app.<pid>.log files and the container events into app.log, ordered by timestamp
    (ties keep file order); the inputs are moved to parts/. Returns the number of records."""
    parts = sorted(log_dir.glob("app.*.log"))
    keyed = []
    for i, src in enumerate([*(p.read_text(encoding="utf-8", errors="replace") for p in parts),
                             "\n".join(events)]):  # fmt: skip
        keyed += [(r[:23], i, j, r) for j, r in enumerate(records(src))]
    keyed.sort()
    (log_dir / "app.log").write_text("".join(r + "\n" for *_, r in keyed), encoding="utf-8",
                                     newline="\n")  # fmt: skip
    keep = log_dir / "parts"
    keep.mkdir(exist_ok=True)
    for p in parts:
        shutil.move(str(p), keep / p.name)
    (keep / "docker_events.log").write_text("".join(x + "\n" for x in events), encoding="utf-8",
                                            newline="\n")  # fmt: skip
    return len(keyed)


def clear(log_dir: Path) -> None:
    for p in [*log_dir.glob("app*.log"), *log_dir.glob("docker_events.jsonl")]:
        p.unlink()
    shutil.rmtree(log_dir / "parts", ignore_errors=True)


def reset(log_dir: Path) -> ContainerEvents:
    """Fresh stack writing into log_dir; returns the event recorder (started once healthy, so the
    reset's own container start is not part of the run)."""
    log_dir.mkdir(parents=True, exist_ok=True)
    faults.compose("down", "--remove-orphans", "--timeout", "10")
    clear(log_dir)
    faults.ENV["DEMO_LOG_DIR"] = log_dir.as_posix()
    for attempt in (1, 2, 3):  # a transient Docker/build error must not end an overnight run
        try:
            faults.compose("up", "-d", "--build")
            break
        except subprocess.CalledProcessError as exc:
            print(f"compose up failed (attempt {attempt}): {(exc.stderr or '')[-800:]}", flush=True)
            if attempt == 3:
                raise
            faults.compose("down", "--remove-orphans", "--timeout", "10", check=False)
            time.sleep(15)
    faults.wait_healthy(180)
    return ContainerEvents(log_dir)


def finish(log_dir: Path, events: ContainerEvents) -> int:
    """Stop recording events, stop traffic and the shop, merge the log. Returns its records."""
    lines = events.stop()
    faults.compose("stop", "--timeout", "10", "loadgen", "app")
    return merge_logs(log_dir, lines)


def unit(fault_id: str, run: int, normal: int, hold: int, recover: int, seed: int) -> dict:
    d = RUNS / f"{fault_id}-r{run}"
    if (d / "gt.json").exists():
        print(f"skip {d.name} (done)", flush=True)
        return json.loads((d / "gt.json").read_text(encoding="utf-8"))
    rnd = random.Random(f"{seed}:{fault_id}:{run}")
    offset = rnd.uniform(0, 60)
    events = reset(d)
    t_reset = datetime.now(UTC).isoformat(timespec="milliseconds")
    print(f"{d.name}: normal {normal + offset:.0f} s", flush=True)
    time.sleep(normal + offset)
    gt = faults.run(fault_id, hold)
    time.sleep(recover)
    n = finish(d, events)
    gt |= {"run": run, "split": split_of(run), "unit": d.name, "stack_reset": t_reset,
           "normal_s": round(normal + offset, 1), "recover_s": recover,
           "log_records": n}  # fmt: skip
    (d / "gt.json").write_text(json.dumps(gt, indent=2) + "\n", encoding="utf-8")
    print(f"{d.name}: done {gt['start']} .. {gt['end']} healthy after "
          f"{gt['healthy_after_cleanup_s']} s", flush=True)  # fmt: skip
    return gt


def healthy(seconds: int) -> None:
    d = DATA / "healthy"
    if (d / "meta.json").exists():
        print("healthy reference exists; delete data/benchmark/healthy to recapture")
        return
    events = reset(d)
    t0 = datetime.now(UTC).isoformat(timespec="milliseconds")
    time.sleep(seconds)
    t1 = datetime.now(UTC).isoformat(timespec="milliseconds")
    finish(d, events)
    (d / "meta.json").write_text(json.dumps({"start": t0, "end": t1, "seconds": seconds}, indent=2)
                                 + "\n", encoding="utf-8")  # fmt: skip
    print(f"healthy reference: {t0} .. {t1}", flush=True)


def checksums() -> None:
    files = sorted(p for p in DATA.rglob("*") if p.is_file() and p.name in ("app.log", "gt.json",
                                                                          "meta.json"))  # fmt: skip
    lines = []
    for p in files:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{h}  {p.relative_to(DATA).as_posix()}")
    (DATA / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"SHA256SUMS: {len(lines)} files")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--healthy", type=int, metavar="SECONDS", help="capture the healthy reference")
    ap.add_argument("--faults", default="all")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--first-run", type=int, default=1)
    ap.add_argument("--normal", type=int, default=300)
    ap.add_argument("--hold", type=int, default=180)
    ap.add_argument("--recover", type=int, default=60)
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args(argv)
    if args.healthy:
        healthy(args.healthy)
        checksums()
        return 0
    ids = sorted(faults.FAULTS) if args.faults == "all" else args.faults.split(",")
    for run in range(args.first_run, args.runs + 1):
        order = ids[:]
        random.Random(f"{args.seed}:order:{run}").shuffle(order)
        for fault_id in order:
            for attempt in (1, 2):
                try:
                    unit(fault_id, run, args.normal, args.hold, args.recover, args.seed)
                    break
                except (RuntimeError, subprocess.CalledProcessError) as exc:
                    print(f"{fault_id}-r{run}: attempt {attempt} failed: {exc}", flush=True)
                    for fid in faults.FAULTS:  # leave nothing injected behind
                        try:
                            faults.cleanup(fid)
                        except Exception:  # noqa: BLE001 - best effort
                            pass
                    if attempt == 2:
                        raise
    faults.compose("down", "--remove-orphans", "--timeout", "10")
    checksums()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
