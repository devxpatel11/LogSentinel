"""End-to-end runs of the whole pipeline (M4): per-role reliability and per-incident time.

    python scripts/run_e2e.py --n 30 [--scribe] [--tag NAME]
    python scripts/run_e2e.py --n 3 --no-save        # cumulative health check: print only

The production orchestrator (app/orchestrator/machine.py) runs SCOUT -> retrieval -> DETECTIVE
-> JUDGE -> SCRIBE, live on Ollama, on the first n DEV bundles of the triage benchmark (never
held-out). Runbooks come from reports/rag/runbook_index.json (the same vectors as Postgres) so
Docker can stay stopped (benchmark protocol). Triage bundles carry no detector score, so
max_score is fixed at 0.95 (it only sets the severity line of the report).

Per role, "valid after <= 2 retries" means:
* SCOUT      a schema-valid reply (no fallback to ``unknown``)
* DETECTIVE  per DETECTIVE round: a reply that is schema- and citation-valid
* JUDGE      per claim: a schema-valid verdict (no fallback to ``unsupported``)
* SCRIBE     a report that passed the fact check and section/length checks (1 retry allowed),
             else the deterministic report is used
Kill criterion (Week 12, M4): any role below 90% valid means shrinking the pipeline.
The gate run (reports/e2e/run30.*) had SCRIBE on; SCRIBE failed it (docs/GATE_W12.md), so the
runtime default is now SCRIBE off (report built by code) and ``--scribe`` reproduces the gate run.
Writes reports/e2e/run<n>[_<tag>].json (every report included, for reading) and .md; an existing
result is never overwritten (pick a new --tag).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_scout import load, wilson  # noqa: E402

from app.llm.client import call  # noqa: E402
from app.orchestrator.machine import Deps, Limits, ListRecorder, Orchestrator  # noqa: E402
from app.rag.incident import RunbookRetriever  # noqa: E402

OUT = ROOT / "reports" / "e2e"
KILL = 0.90


def rate(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None,
            "wilson95": [round(lo, 4), round(hi, 4)]}  # fmt: skip


def role_counts(row: dict) -> dict[str, tuple[int, int]]:
    """(valid, total) per role for one incident."""
    st = row["stats"]
    out: dict[str, tuple[int, int]] = {}
    if st.get("scout"):
        out["scout"] = (int(not st["scout"]["fallback"]), 1)
    det = st.get("detective") or []
    if det:
        out["detective"] = (sum(d["kinds"][-1] == "ok" for d in det), len(det))
    j = st.get("judge") or {}
    claims = j.get("calls", 0) - j.get("invalid", 0) + j.get("fallbacks", 0)
    if claims:
        out["judge"] = (claims - j["fallbacks"], claims)
    if st.get("scribe") and st["scribe"].get("enabled", True):
        out["scribe"] = (int(st["scribe"]["source"] == "scribe"), 1)
    return out


def summarise(rows: list[dict]) -> dict:
    roles: dict[str, list[int]] = {r: [0, 0] for r in ("scout", "detective", "judge", "scribe")}
    for row in rows:
        for role, (k, n) in role_counts(row).items():
            roles[role][0] += k
            roles[role][1] += n
    per_role = {r: rate(k, n) for r, (k, n) in roles.items()}
    secs = [r["seconds"] for r in rows]
    return {
        "n": len(rows),
        "states": dict(Counter(r["state"] for r in rows)),
        "per_role_valid": per_role,
        "below_kill_line": [r for r, v in per_role.items() if v["n"] and v["rate"] < KILL],
        "median_s": round(statistics.median(secs), 1),
        "p90_s": round(sorted(secs)[max(0, int(0.9 * len(secs)) - 1)], 1),
        "max_s": round(max(secs), 1),
        "verified_cause": rate(sum(r["verified_cause"] for r in rows), len(rows)),
        "detective_rounds": dict(Counter(r["stats"]["detective_rounds"] for r in rows)),
        "with_runbook": sum(bool(r["runbook_ids"]) for r in rows),
    }


def to_md(res: dict) -> str:
    s = res["summary"]
    out = [
        f"# End-to-end pipeline, {s['n']} dev incidents",
        "",
        f"Run {res['run_at']}; models: {res['models']}; SCRIBE "
        + ("on." if res.get("scribe_enabled", True) else "off (report built by code)."),
        "",
        "| role | valid after <= 2 retries | 95% Wilson | kill line 0.90 |",
        "|---|---|---|---|",
    ]
    for role, v in s["per_role_valid"].items():
        if not v["n"]:  # role not called (SCRIBE off)
            out.append(f"| {role} | not called | - | - |")
            continue
        ok = "below" if role in s["below_kill_line"] else "ok"
        out.append(f"| {role} | {v['k']}/{v['n']} = {v['rate']:.2f} | "
                   f"[{v['wilson95'][0]:.2f}, {v['wilson95'][1]:.2f}] | {ok} |")  # fmt: skip
    vc = s["verified_cause"]
    out += [
        "",
        f"Final states: {s['states']}. Per-incident time: median {s['median_s']} s, "
        f"p90 {s['p90_s']} s, max {s['max_s']} s.",
        f"Reports with a verified cause: {vc['k']}/{vc['n']}; DETECTIVE rounds per incident: "
        f"{s['detective_rounds']}; incidents with a runbook above the cut-off: "
        f"{s['with_runbook']}.",
        "",
        "| incident | source | label | SCOUT | state | verified | rounds | report | s |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in res["rows"]:
        out.append(f"| {r['incident_id']} | {r['source']} | {r['label']} | {r['category']} | "
                   f"{r['state']} | {r['verified_cause']} | {r['stats']['detective_rounds']} | "
                   f"{r['report_source']} | {r['seconds']} |")  # fmt: skip
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--scribe", action="store_true", help="four roles, as in the Week 12 gate run")
    ap.add_argument("--tag", default="", help="suffix of the output name")
    ap.add_argument("--no-save", action="store_true", help="print the summary, write nothing")
    args = ap.parse_args(argv)
    name = f"run{args.n}" + (f"_{args.tag}" if args.tag else "")
    if not args.no_save and (OUT / f"{name}.json").exists():
        print(f"refused: {OUT.name}/{name}.json exists; results are never overwritten")
        return 2
    from app.llm.config import get_models_config

    items = load("dev")[: args.n]
    retriever = RunbookRetriever.from_index()
    llm = lambda role, msgs, schema, **kw: call(role, msgs, schema, sessions=None, **kw)  # noqa: E731
    deps = Deps(llm=llm, retrieve=retriever.retrieve, use_scribe=args.scribe)
    orch = Orchestrator(deps, Limits())
    rows = []
    for i, (label, bundle) in enumerate(items, 1):
        orch.recorder = ListRecorder()
        out = orch.run(bundle, 0.95)
        rep = out.report
        rows.append({
            "incident_id": bundle.incident_id, "source": label["source"], "label": label["label"],
            "category": out.scout.category.value if out.scout else None,
            "state": out.state.value, "error": out.error, "seconds": out.seconds,
            "runbook_ids": [c.id for c in out.chunks],
            "hypotheses": [h.model_dump() for h in out.detective.hypotheses]
            if out.detective
            else [],
            "verdicts": [v.model_dump() for v in out.verdicts.verdicts] if out.verdicts else [],
            "verified_cause": bool(rep and rep.verified_cause),
            "report_source": rep.source if rep else None,
            "fact_check_violations": rep.fact_check_violations if rep else [],
            "report": rep.markdown if rep else out.fallback_summary,
            "trace": [e[1] for e in orch.recorder.events],
            "stats": out.stats,
        })  # fmt: skip
        print(f"[{i}/{len(items)}] {bundle.incident_id} {out.state.value} "
              f"cat={rows[-1]['category']} verified={rows[-1]['verified_cause']} "
              f"report={rows[-1]['report_source']} {out.seconds:.0f} s", flush=True)  # fmt: skip
    cfg = get_models_config().roles
    res = {
        "run_at": time.strftime("%Y-%m-%d %H:%M"),
        "scribe_enabled": args.scribe,
        "models": {
            r: cfg[r].model.split("/")[-1] for r in ("scout", "detective", "judge", "scribe")
        },
        "summary": summarise(rows),
        "rows": rows,
    }
    if args.no_save:
        print(to_md(res).split("\n\n| incident")[0])
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=2, default=str) + "\n", "utf-8")
    (OUT / f"{name}.md").write_text(to_md(res), encoding="utf-8")
    print(to_md(res).split("\n\n| incident")[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
