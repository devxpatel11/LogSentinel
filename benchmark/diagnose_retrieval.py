"""Post-hoc retrieval diagnosis for the error analysis (N4, docs/ERROR_ANALYSIS.md).

    python benchmark/diagnose_retrieval.py [--out reports/benchmark/retrieval_diagnosis.txt]

For every held-out (test) incident whose fault has a matching runbook in the corpus, rebuild the
exact retrieval query the frozen system used (``incident_query`` with SCOUT's stored key lines),
rank the corpus, and report where the matching runbook landed. Then simulate two candidate changes
(a severity-ordered, de-duplicated query; a larger k / lower cut-off) and count how often the
matching runbook would reach DETECTIVE.

POST-HOC: the candidates are measured on the same test bundles the analysis looked at, so the
counts are leads for future work, not results. No LLM is called; only the query embedding
(Ollama, nomic-embed-text) is needed. Reads data/processed/triage/bundles.jsonl (data junction).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.llm.scout import WITHHELD, shown  # noqa: E402
from app.rag.incident import RunbookRetriever, incident_query, retrieval_config  # noqa: E402
from app.schemas import EvidenceBundle, ScoutOutput  # noqa: E402

# Runbooks that describe each injected mechanism (written before this analysis, Week 11 corpus).
# disk_full and oom are left out: their matching runbook was retrieved in every test run.
MATCHING = {
    "bad_config": {"pg-host-resolve-01", "docker-dns-compose-01", "config-env-01",
                   "config-after-deploy-01"},
    "net_delay": {"net-latency-db-01"},
    "cpu_stress": {"docker-cpu-limit-01", "app-slow-all-endpoints-01"},
    "db_down": {"pg-conn-refused-01", "pg-server-closed-01"},
    "dep_5xx": {"dep-http-5xx-01"},
    "pool_exhaust": {"pg-lock-wait-01", "pg-long-transaction-01"},
}  # fmt: skip
LEVEL = re.compile(r"\b(CRITICAL|FATAL|ERROR|WARNING|WARN|INFO|DEBUG)\b")
SEVERITY = {"CRITICAL": 0, "FATAL": 0, "ERROR": 1, "WARNING": 2, "WARN": 2, "INFO": 3, "DEBUG": 4}


def severity_query(bundle: dict, n: int = 5) -> str:
    """Candidate: most severe lines first, one line per distinct message (numbers masked)."""

    def level(text: str) -> int:
        m = LEVEL.search(text)
        return SEVERITY[m.group(1)] if m else 3

    def key(text: str) -> str:
        m = LEVEL.search(text)
        return re.sub(r"\d+", "#", text[m.end() :] if m else text)[:80]

    seen: set[str] = set()
    out: list[str] = []
    for line in sorted(bundle["lines"], key=lambda x: (level(x["text"]), x["id"])):
        text = shown(line["text"])
        if text == WITHHELD or key(text) in seen:
            continue
        seen.add(key(text))
        out.append(text[:200])
        if len(out) == n:
            break
    return "\n".join(out)


def load() -> tuple[list[dict], dict[str, dict]]:
    labels = csv.reader((ROOT / "benchmark/triage/labels.csv").open(encoding="utf-8"))
    unit_to_inc = {
        json.loads(r[7])["gold"].split()[1]: r[0]
        for r in labels
        if len(r) > 7 and r[7].startswith("{") and "injected" in r[7]
    }
    bundles = {}
    for line in (ROOT / "data/processed/triage/bundles.jsonl").open(encoding="utf-8"):
        b = json.loads(line)
        bundles[b["incident_id"]] = b
    outputs = [
        json.loads(x)
        for x in (ROOT / "reports/benchmark/outputs/test_full.jsonl").open(encoding="utf-8")
    ]
    outputs = [o for o in outputs if o["fault_id"] in MATCHING]
    return outputs, {o["unit"]: bundles[unit_to_inc[o["unit"]]] for o in outputs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "reports/benchmark/retrieval_diagnosis.txt")
    args = ap.parse_args(argv)
    cfg = retrieval_config()
    retriever = RunbookRetriever.from_index()
    outputs, bundles = load()
    lines = ["POST-HOC retrieval diagnosis on the test split (see docs/ERROR_ANALYSIS.md).", ""]
    queries: dict[str, dict[str, str]] = {}
    for o in outputs:
        b = bundles[o["unit"]]
        ev = EvidenceBundle.model_validate({k: b[k] for k in EvidenceBundle.model_fields if k in b})
        sc = o["db"]["scout"]
        scout = ScoutOutput.model_validate({k: sc[k] for k in ScoutOutput.model_fields if k in sc})
        queries[o["unit"]] = {
            "frozen": incident_query(ev, scout, cfg["max_query_lines"]),
            "severity": severity_query(b, cfg["max_query_lines"]),
        }
        ranking = retriever.ranker.search(queries[o["unit"]]["frozen"])
        ids = [c for c, _ in ranking]
        rank, best = min((ids.index(c) + 1, c) for c in MATCHING[o["fault_id"]] if c in ids)
        top3 = ", ".join(f"{c} {s:.3f}" for c, s in ranking[:3])
        lines.append(
            f"{o['unit']:16} delivered={o['runbook_ids']} | top-3: {top3} | "
            f"matching runbook {best} at rank {rank} ({dict(ranking)[best]:.3f})"
        )
    lines += ["", f"frozen config: k={cfg['k']} cut-off={cfg['cutoff']}", ""]
    for k, cut in ((cfg["k"], cfg["cutoff"]), (5, cfg["cutoff"]), (5, 0.40)):
        for name in ("frozen", "severity"):
            hit = chunks = 0
            for o in outputs:
                ranking = retriever.ranker.search(queries[o["unit"]][name])
                got = [c for c, s in ranking[:k] if s >= cut]
                hit += bool(set(got) & MATCHING[o["fault_id"]])
                chunks += len(got)
            lines.append(
                f"k={k} cut-off={cut:.4f} query={name:8}: matching runbook delivered "
                f"{hit}/{len(outputs)}, chunks delivered {chunks}"
            )
    text = "\n".join(lines) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
