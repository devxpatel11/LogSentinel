"""Add the fault-injection benchmark's bundles to the triage benchmark (N2 step 4).

    python scripts/add_demo_triage.py           # after benchmark/detect.py

Every detected benchmark run (data/benchmark/runs/<fault>-r<run>/bundle.json) becomes one more
triage item: source ``DEMO``, anchor_tag = the fault id, label = the fault's taxonomy category
from its ground truth (a GOLD label: we injected the fault, unlike the rule-assigned silver labels
of the LogHub bundles). The split follows the benchmark's (benchmark/SPLIT.md): runs 1-2 ->
``demo_dev``, runs 3-5 -> ``demo_test``. New split names on purpose: the K3 ``dev`` / ``heldout``
sets were frozen and evaluated once in Week 10, so these items must not change them
(SCOUT's category accuracy on the test runs is the ``scout_only`` row of benchmark/score.py).

Idempotent: a bundle already listed is skipped. Re-run after scripts/build_triage_benchmark.py,
which rewrites both files from the LogHub sources only.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from build_triage_benchmark import OUT_DATA, OUT_REPO  # noqa: E402

from app.incidents.bundle import bundle_json  # noqa: E402
from app.schemas import EvidenceBundle  # noqa: E402

RUNS = (ROOT / "data" / "benchmark" / "runs").resolve()
SPLIT = {"dev": "demo_dev", "test": "demo_test"}


def demo_items(runs: Path = RUNS) -> list[tuple[dict, str]]:
    out = []
    for d in sorted(runs.glob("*-r*")):
        gt_f, b_f = d / "gt.json", d / "bundle.json"
        if not (gt_f.exists() and b_f.exists()):
            continue  # not run, or not detected (a detection miss has no bundle)
        gt = json.loads(gt_f.read_text(encoding="utf-8"))
        b = EvidenceBundle.model_validate(json.loads(b_f.read_text(encoding="utf-8"))["bundle"])
        raw = bundle_json(b)
        row = {"incident_id": b.incident_id, "source": "DEMO", "anchor_tag": gt["fault_id"],
               "window_start": b.window_start.isoformat(), "lines": len(b.lines),
               "tokens": b.token_count, "label": gt["category"],
               "votes": json.dumps({"gold": f"injected {gt['unit']}"}),
               "sha256": hashlib.sha256(raw).hexdigest(), "split": SPLIT[gt["split"]]}  # fmt: skip
        out.append((row, raw.decode("utf-8")))
    return out


def main() -> int:
    labels, bundles = OUT_REPO / "labels.csv", OUT_DATA / "bundles.jsonl"
    rows = list(csv.DictReader(labels.open(encoding="utf-8")))
    known = {r["incident_id"] for r in rows}
    new = [(r, raw) for r, raw in demo_items() if r["incident_id"] not in known]
    if not new:
        print("nothing to add")
        return 0
    with labels.open("a", newline="", encoding="utf-8") as fh:
        csv.DictWriter(fh, fieldnames=list(rows[0])).writerows(r for r, _ in new)
    with bundles.open("a", encoding="utf-8") as fh:
        fh.writelines(raw + "\n" for _, raw in new)
    for split in SPLIT.values():
        n = sum(r["split"] == split for r, _ in new)
        print(f"{split}: +{n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
