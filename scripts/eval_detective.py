"""Run DETECTIVE on dev bundles and record its reliability (L3).

    python scripts/eval_detective.py --split dev [--n 20]
    python scripts/eval_detective.py --split dev --source HDFS --n 5   # supplement: dev_hdfs.*

For each bundle: SCOUT (live) -> runbook retrieval (configs/retrieval.yaml; vectors from
reports/rag/runbook_index.json, query embedded by Ollama) -> DETECTIVE (live, at most 2 retries).
Records per bundle: attempts, schema-invalid and citation-invalid attempts, final validity,
latency, the runbook ids provided and the full hypotheses (read by hand and by CRITIC).
Rates: schema-valid and citation-valid after <= 2 retries, and on the first attempt, with 95%
Wilson intervals. Bundles: the first n dev bundles of the triage benchmark (the same order as
``eval_scout.py --smoke``), never held-out ones. Writes reports/detective/<split>.json/.md.
Run with Docker stopped (benchmark protocol, docs/LLM_BENCH.md); nothing is written to Postgres.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_scout import load, wilson  # noqa: E402

from app.llm.client import call  # noqa: E402
from app.llm.config import get_models_config  # noqa: E402
from app.llm.detective import DetectiveFailed, run_detective  # noqa: E402
from app.llm.scout import run_scout, shown  # noqa: E402
from app.rag.incident import RunbookRetriever, incident_query  # noqa: E402

OUT = ROOT / "reports" / "detective"


def rate(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {
        "k": k,
        "n": n,
        "rate": round(k / n, 4) if n else None,
        "wilson95": [round(lo, 4), round(hi, 4)],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", choices=["dev"], default="dev")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--source", choices=["BGL", "HDFS"], help="only bundles from this dataset")
    ap.add_argument("--tag", default="", help="suffix for the report name (gate re-runs)")
    args = ap.parse_args(argv)
    items = [x for x in load(args.split) if args.source in (None, x[0]["source"])][: args.n]
    name = args.split + (f"_{args.source.lower()}" if args.source else "")
    name += f"_{args.tag}" if args.tag else ""
    retriever = RunbookRetriever.from_index()
    llm = lambda role, msgs, schema, **kw: call(role, msgs, schema, sessions=None, **kw)  # noqa: E731
    rows = []
    for i, (label, bundle) in enumerate(items, 1):
        t0 = time.perf_counter()
        scout = run_scout(bundle, llm=llm)
        t1 = time.perf_counter()
        chunks = retriever.retrieve(incident_query(bundle, scout))
        t2 = time.perf_counter()
        row = {
            "incident_id": bundle.incident_id,
            "source": label["source"],
            "label": label["label"],
            "scout_category": scout.category.value,
            "runbook_ids": [c.id for c in chunks],
            "runbook_scores": [c.score for c in chunks],
            "scout_s": round(t1 - t0, 1),
            "retrieval_s": round(t2 - t1, 2),
        }
        try:
            run = run_detective(bundle, scout, chunks, llm=llm)
            row |= {
                "valid": True,
                "stats": run.stats,
                "hypotheses": [h.model_dump() for h in run.output.hypotheses],
            }
        except DetectiveFailed as exc:
            row |= {"valid": False, "stats": exc.stats, "hypotheses": []}
        row["detective_s"] = round(time.perf_counter() - t2, 1)
        row["lines"] = {ln.id: shown(ln.text) for ln in bundle.lines}
        rows.append(row)
        print(
            f"[{i}/{len(items)}] {bundle.incident_id} {label['source']} "
            f"scout={row['scout_category']}"
            f" runbooks={row['runbook_ids']} valid={row['valid']} attempts="
            f"{row['stats']['attempts']} {row['detective_s']} s",
            flush=True,
        )
    n = len(rows)
    schema_ok = sum(r["stats"]["kinds"][-1] != "schema" for r in rows)  # final answer parsed
    first = sum(r["valid"] and r["stats"]["attempts"] == 1 for r in rows)
    res = {
        "split": args.split,
        "n": n,
        "model": get_models_config().roles["detective"].model,
        "schema_valid_after_retries": rate(schema_ok, n),
        "citation_valid_after_retries": rate(sum(r["valid"] for r in rows), n),
        "valid_first_attempt": rate(first, n),
        "attempts_total": sum(r["stats"]["attempts"] for r in rows),
        "schema_invalid_attempts": sum(r["stats"]["schema_invalid"] for r in rows),
        "citation_invalid_attempts": sum(r["stats"]["citation_invalid"] for r in rows),
        "with_runbook": sum(bool(r["runbook_ids"]) for r in rows),
        "detective_s_median": statistics.median(r["detective_s"] for r in rows),
        "rows": rows,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    md = [
        f"# DETECTIVE on {n} {name} bundles ({res['model']})",
        "",
        "| Measure | Value | 95% Wilson |",
        "|---|---|---|",
    ]
    for key in (
        "schema_valid_after_retries",
        "citation_valid_after_retries",
        "valid_first_attempt",
    ):
        r = res[key]
        md.append(
            f"| {key.replace('_', ' ')} | {r['k']}/{r['n']} = {r['rate']:.2f} | "
            f"[{r['wilson95'][0]:.2f}, {r['wilson95'][1]:.2f}] |"
        )
    md += [
        "",
        f"Attempts: {res['attempts_total']} "
        f"(schema-invalid {res['schema_invalid_attempts']}, "
        f"citation-invalid {res['citation_invalid_attempts']}); bundles with a runbook chunk "
        f"above the cut-off: {res['with_runbook']}/{n}; median DETECTIVE time "
        f"{res['detective_s_median']} s.",
    ]
    (OUT / f"{name}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
