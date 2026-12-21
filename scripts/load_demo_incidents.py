"""Load fault-injection benchmark incidents into the incidents table, for the interface (O1/O3).

    python scripts/load_demo_incidents.py --outputs reports/benchmark/outputs/test_full.jsonl
    python scripts/load_demo_incidents.py --enqueue --split dev [--limit 3]

``--outputs``: replay stored pipeline results (benchmark/score.py) without calling any model; each
incident gets its bundle, SCOUT/DETECTIVE/JUDGE/SCRIBE outputs and its state trace, exactly as
the analysis worker would have stored them. ``--enqueue``: insert the benchmark bundles as
``pending`` incidents and enqueue the real analysis job (the stack's analysis worker must run:
``python -m app.workers.main --analysis``). Both are idempotent: an existing incident is skipped.
Source names are ``demo-shop:<fault>-r<run>`` so benchmark incidents are recognisable.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db.models import Incident, IncidentEvent  # noqa: E402
from app.db.session import get_sessionmaker  # noqa: E402
from app.orchestrator.jobs import create_incident, enqueue_analysis  # noqa: E402
from app.schemas import EvidenceBundle  # noqa: E402

DATA = ROOT / "data" / "benchmark" / "runs"


def load_outputs(sessions, path: Path) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    added = skipped = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if not row.get("db"):
            skipped += 1  # not detected: no incident exists
            continue
        b = json.loads((DATA / row["unit"] / "bundle.json").read_text(encoding="utf-8"))
        bundle = EvidenceBundle.model_validate(b["bundle"])
        with sessions() as db:
            if not create_incident(db, bundle, f"demo-shop:{row['unit']}", b["max_score"]):
                skipped += 1
                continue
            db.query(Incident).filter(Incident.id == bundle.incident_id).update(row["db"])
            for seq, (frm, to) in enumerate(row["trace"], 1):
                db.add(IncidentEvent(incident_id=bundle.incident_id, seq=seq, from_state=frm,
                                     to_state=to, detail={"replayed_from": path.name}))  # fmt: skip
            db.commit()
            added += 1
    return added, skipped


def enqueue(sessions, split: str, limit: int | None) -> int:  # type: ignore[no-untyped-def]
    runs = {"dev": (1, 2), "test": (3, 4, 5)}[split]
    n = 0
    for d in sorted(DATA.glob("*-r*")):
        if not (d / "bundle.json").exists() or int(d.name.rsplit("-r", 1)[1]) not in runs:
            continue
        b = json.loads((d / "bundle.json").read_text(encoding="utf-8"))
        bundle = EvidenceBundle.model_validate(b["bundle"])
        with sessions() as db:
            created = create_incident(db, bundle, f"demo-shop:{d.name}", b["max_score"])
            db.commit()
        if created:
            enqueue_analysis(bundle.incident_id)
            n += 1
        if limit and n >= limit:
            break
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--outputs", type=Path, help="a reports/benchmark/outputs/*.jsonl file")
    ap.add_argument("--enqueue", action="store_true", help="analyse with the real worker")
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args(argv)
    sessions = get_sessionmaker()
    if args.outputs:
        added, skipped = load_outputs(sessions, args.outputs)
        print(f"loaded {added} incidents from {args.outputs.name}; skipped {skipped}")
    if args.enqueue:
        print(f"enqueued {enqueue(sessions, args.split, args.limit)} incidents for analysis")
    if not (args.outputs or args.enqueue):
        ap.error("give --outputs and/or --enqueue")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
