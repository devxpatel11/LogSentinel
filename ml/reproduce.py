"""One-command reproduction (P3): ``make reproduce``.

    python ml/reproduce.py [--dataset HDFS] [--skip-rebuild]

Order (stops at the first failure of steps 1-2, runs every model step after that):
  1. checksums: every input listed in docs/data.sha256 must exist and match, else exit 2;
  2. environment: Python, package versions, torch threads, platform, git commit (and whether the
     working tree has uncommitted changes) -- printed and stored with the result;
  3. rebuild: sessions and features are rebuilt into data/reproduce/<DS> (never over the canonical
     data/processed/<DS>) and compared array by array (content, not zip bytes, because .npz files
     carry write timestamps); every file must be identical;
  4. models: baselines, MLP and LSTM retrained from their frozen configs and seeds with
     ``--reproduce`` (no tuning, no new model selection: ledger rows tagged purpose=reproduction);
     each test F1 must be within +-0.01 of the ledger's final F1;
  5. the test ledger check (``ml/evaluate.py --check-only``): every final model still used the
     test set exactly once;
  6. export: every final and reproduction MLflow run as JSON to reports/mlflow_runs.json.
The result goes to reports/reproduce/run_<UTC time>.json and reports/reproduce/latest.json; when
a previous latest.json exists, the per-model F1 differences between the two runs are added (the
masterbook's two-run check: within +-0.01). Seeds are fixed inside each training script (random,
numpy and torch via app.ml.nn.torch_mlp.set_seed, plus seeded data-loader generators). Results on
other hardware or thread counts can differ slightly for the neural models (floating-point
summation order); the tolerance absorbs that, and the thread count is recorded. CPU runtime on
the reference laptop is in docs/REPRODUCE.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
TOL = 0.01
PACKAGES = ("numpy", "scipy", "scikit-learn", "torch", "mlflow", "drain3", "pandas")
MODEL_STEPS = {
    "baselines": ["ml/training/train_baselines.py", "--reproduce"],
    "mlp": ["ml/training/train_mlp.py", "--reproduce"],
    "lstm": ["ml/training/train_lstm.py", "--reproduce"],
}


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


def check_sums(listing: Path, root: Path = ROOT) -> list[dict]:
    """Lines '<sha256> *<relative path>' (sha256sum binary format) -> one result per file."""
    out = []
    for line in listing.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        want, name = line.split(maxsplit=1)
        path = root / name.lstrip("*")
        got = sha256(path) if path.exists() else None
        out.append({"file": name.lstrip("*"), "ok": got == want, "missing": got is None})
    return out


def environment() -> dict:
    def version(pkg: str) -> str | None:
        try:
            return metadata.version(pkg)
        except metadata.PackageNotFoundError:
            return None

    def git(*args: str) -> str:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
        return r.stdout.strip()

    import torch

    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "torch_threads": torch.get_num_threads(),
        "packages": {p: version(p) for p in PACKAGES},
        "git_commit": git("rev-parse", "--short", "HEAD"),
        "git_uncommitted_changes": bool(git("status", "--porcelain")),
    }


# Top-level JSON keys that record WHEN a file was built, not what it contains (build_sessions.py
# writes "built"; it is carried into features/meta.json). Like the .npz write times, ignored.
BUILD_TIME_KEYS = ("built",)


def content_digest(path: Path) -> str:
    """Digest of what a file contains: arrays by name for .npz/.npy, parsed JSON for .json
    (without the build-time keys)."""
    import numpy as np

    h = hashlib.sha256()
    if path.suffix == ".npz":
        with np.load(path, allow_pickle=False) as z:
            for key in sorted(z.files):
                a = z[key]
                h.update(key.encode() + str(a.dtype).encode() + str(a.shape).encode())
                h.update(np.ascontiguousarray(a).tobytes())
    elif path.suffix == ".npy":
        a = np.load(path, allow_pickle=False)
        h.update(str(a.dtype).encode() + str(a.shape).encode() + np.ascontiguousarray(a).tobytes())
    elif path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = {k: v for k, v in data.items() if k not in BUILD_TIME_KEYS}
        h.update(json.dumps(data, sort_keys=True).encode())
    else:
        h.update(path.read_bytes())
    return h.hexdigest()


def compare_trees(canonical: Path, rebuilt: Path, names: list[str]) -> list[dict]:
    rows = []
    for name in names:
        a, b = canonical / name, rebuilt / name
        same = a.exists() and b.exists() and content_digest(a) == content_digest(b)
        rows.append({"file": name, "identical": same, "rebuilt_exists": b.exists()})
    return rows


REBUILT_FILES = [
    "sessions.npz",
    "templates.json",
    "features/meta.json",
    "features/train_counts.npz",
    "features/val_counts.npz",
    "features/test_counts.npz",
    "features/train_seq.npz",
    "features/val_seq.npz",
    "features/test_seq.npz",
    "features/train_normal_idx.npy",
]


def run(cmd: list[str], log: list[str]) -> tuple[int, str, float]:
    t0 = time.perf_counter()
    r = subprocess.run(
        [PY, *cmd], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    secs = time.perf_counter() - t0
    shown = " ".join(cmd).replace(str(ROOT) + os.sep, "")  # repo-relative: no user paths in reports
    log.append(f"$ python {shown}  (exit {r.returncode}, {secs:.0f} s)")
    out = r.stdout + r.stderr
    print(out[-3000:], flush=True)
    return r.returncode, out, secs


def reproduction_rows(since: str, dataset: str) -> dict[str, float]:
    from app.ml.tracking import ledger_rows

    return {
        r["model"]: r["test_f1"]
        for r in ledger_rows()
        if r["purpose"] == "reproduction" and r.get("dataset") == dataset and r["time"] >= since
    }


def final_rows(dataset: str) -> dict[str, float]:
    from app.ml.tracking import ledger_rows

    return {
        r["model"]: r["test_f1"]
        for r in ledger_rows()
        if r["purpose"] == "final" and r.get("dataset") == dataset
    }


def export_mlflow(out: Path) -> int:
    from app.ml.tracking import _mlflow

    mlflow = _mlflow(None)
    runs = mlflow.search_runs(
        search_all_experiments=True, filter_string="tags.final = 'True'", output_format="list"
    )
    rows = [
        {
            "experiment_id": r.info.experiment_id,
            "run_id": r.info.run_id,
            "run_name": r.info.run_name,
            "start_time_utc": datetime.fromtimestamp(r.info.start_time / 1000, UTC).isoformat(),
            "purpose": r.data.tags.get("purpose"),
            "params": dict(sorted(r.data.params.items())),
            "metrics": dict(sorted(r.data.metrics.items())),
        }
        for r in runs
    ]
    rows.sort(key=lambda r: (r["start_time_utc"], r["run_name"] or ""))
    out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    return len(rows)


def compare_runs(prev: dict, cur: dict, tol: float = TOL) -> dict:
    a, b = prev.get("reproduced_f1", {}), cur.get("reproduced_f1", {})
    diffs = {m: round(abs(b[m] - a[m]), 6) for m in sorted(set(a) & set(b))}
    return {
        "previous_run": prev.get("started"),
        "max_abs_diff": max(diffs.values(), default=None),
        "within_tolerance": all(d <= tol for d in diffs.values()) and bool(diffs),
        "per_model": diffs,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataset", default="HDFS", choices=["HDFS"])
    ap.add_argument("--skip-rebuild", action="store_true", help="skip step 3 (debugging only)")
    ap.add_argument("--sums", type=Path, default=ROOT / "docs" / "data.sha256")
    ap.add_argument(
        "--data-root", type=Path, default=ROOT, help="paths in --sums are relative to it"
    )
    args = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    started = datetime.now(UTC).isoformat(timespec="seconds")
    t_all = time.perf_counter()
    log: list[str] = []
    result: dict = {"started": started, "dataset": args.dataset, "tolerance": TOL}

    print("== 1. checksums (docs/data.sha256)", flush=True)
    sums = check_sums(args.sums, args.data_root)
    result["checksums"] = sums
    for s in sums:
        print(
            f"  {'OK  ' if s['ok'] else 'FAIL'} {s['file']}{' (missing)' if s['missing'] else ''}"
        )
    if not all(s["ok"] for s in sums):
        print("STOP: input checksum mismatch; nothing was rebuilt or trained", flush=True)
        return 2

    print("== 2. environment", flush=True)
    result["environment"] = environment()
    print(json.dumps(result["environment"], indent=2), flush=True)

    ok = True
    if not args.skip_rebuild:
        print("== 3. rebuild sessions and features into data/reproduce/", flush=True)
        rebuilt_root = ROOT / "data" / "reproduce"
        (rebuilt_root / args.dataset).mkdir(parents=True, exist_ok=True)
        canonical_meta = ROOT / "data" / "processed" / args.dataset / "sessions_meta.json"
        parser = json.loads(canonical_meta.read_text(encoding="utf-8"))["parser"]  # same parser
        steps = [
            [
                "ml/training/build_sessions.py",
                "--dataset",
                args.dataset,
                "--parser",
                parser,
                "--out",
                str(rebuilt_root),
            ],  # fmt: skip
            [
                "ml/training/build_features.py",
                "--dataset",
                args.dataset,
                "--root",
                str(rebuilt_root),
            ],
        ]
        secs = {}
        for cmd in steps:
            code, _, s = run(cmd, log)
            secs[Path(cmd[0]).stem] = round(s)
            if code:
                print("STOP: rebuild failed", flush=True)
                result["rebuild"] = {"failed": cmd[0]}
                return 1
        cmp = compare_trees(
            ROOT / "data" / "processed" / args.dataset, rebuilt_root / args.dataset, REBUILT_FILES
        )
        result["rebuild"] = {"seconds": secs, "files": cmp}
        same = all(c["identical"] for c in cmp)
        ok &= same
        for c in cmp:
            print(f"  {'identical' if c['identical'] else 'DIFFERENT'}  {c['file']}")

    print("== 4. models from frozen configs and seeds (--reproduce)", flush=True)
    since = datetime.now(UTC).isoformat(timespec="seconds")
    result["model_steps"] = {}
    for name, cmd in MODEL_STEPS.items():
        code, _, s = run([*cmd, "--dataset", args.dataset], log)
        result["model_steps"][name] = {"exit": code, "seconds": round(s)}
        ok &= code == 0
    reproduced = reproduction_rows(since, args.dataset)
    finals = final_rows(args.dataset)
    table = {
        m: {"final": finals[m], "reproduced": f1, "abs_diff": round(abs(f1 - finals[m]), 6)}
        for m, f1 in sorted(reproduced.items())
        if m in finals
    }
    result["reproduced_f1"] = reproduced
    result["vs_ledger"] = table
    expected = {"logreg", "random_forest", "pca", "isolation_forest"} | {
        f"{m}_seed{s}" for m in ("mlp", "lstm") for s in (0, 1, 2)
    }
    result["missing_models"] = sorted(expected - set(table))
    ok &= not result["missing_models"] and all(r["abs_diff"] <= TOL for r in table.values())
    for m, r in table.items():
        print(f"  {m:17s} final {r['final']:.4f}  reproduced {r['reproduced']:.4f}  "
              f"diff {r['abs_diff']:.4f}")  # fmt: skip

    print("== 5. test ledger check", flush=True)
    code, out, _ = run(["ml/evaluate.py", "--check-only"], log)
    result["ledger_check"] = {"exit": code, "output": out.strip().splitlines()[-1:]}
    ok &= code == 0

    print("== 6. export MLflow runs", flush=True)
    result["mlflow_runs_exported"] = export_mlflow(ROOT / "reports" / "mlflow_runs.json")

    out_dir = ROOT / "reports" / "reproduce"
    out_dir.mkdir(parents=True, exist_ok=True)
    latest = out_dir / "latest.json"
    if latest.exists():
        result["vs_previous_run"] = compare_runs(json.loads(latest.read_text(encoding="utf-8")),
                                                 result)  # fmt: skip
    result["log"] = log
    result["total_seconds"] = round(time.perf_counter() - t_all)
    result["ok"] = bool(ok)
    stamp = started.replace(":", "").replace("-", "").replace("+0000", "Z")
    text = json.dumps(result, indent=2) + "\n"
    (out_dir / f"run_{stamp}.json").write_text(text, encoding="utf-8")
    latest.write_text(text, encoding="utf-8")
    print(f"{'REPRODUCED' if ok else 'NOT REPRODUCED'} in {result['total_seconds']} s "
          f"-> reports/reproduce/run_{stamp}.json")  # fmt: skip
    if "vs_previous_run" in result:
        print(f"vs previous run: {json.dumps(result['vs_previous_run'])}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
