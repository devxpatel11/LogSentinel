"""Build the JUDGE seeded-fabrication benchmark (M0): benchmark/judge/spec.yaml -> items.jsonl.

    python scripts/build_judge_benchmark.py [--show]

For every true claim in the spec, the cited lines are fetched from the labelled DEV bundle with
``app.llm.judge.cited_lines`` (exactly what JUDGE sees at runtime) and one corrupted item is
derived from it. Expected labels follow the recipe in benchmark/judge/README.md. The build is
deterministic; ``items.sha256`` pins the result so a later edit cannot go unnoticed.
``--show`` prints every item for a by-hand review of the cited text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_scout import load  # noqa: E402

from app.llm.judge import cited_lines  # noqa: E402

DIR = ROOT / "benchmark" / "judge"
EXPECTED = {
    "true": "supported",
    "swapped_cause": "unsupported",
    "other_incident": "unsupported",
    "number_changed": "partial",
    "irrelevant_line": "unsupported",
    "overstated": "partial",
}
PER_TYPE = 6


def build(spec: dict) -> list[dict]:
    bundles = {b.incident_id: b for _, b in load("dev")}
    by_id = {t["id"]: t for t in spec["items"]}
    out: list[dict] = []
    for t in spec["items"]:
        b = bundles[t["incident"]]
        known = {ln.id for ln in b.lines}
        missing = set(t["lines"]) - known
        if missing:
            raise SystemExit(f"{t['id']}: line ids {sorted(missing)} not in {t['incident']}")
        out.append(
            {
                "item_id": t["id"],
                "kind": "true",
                "expected": EXPECTED["true"],
                "incident_id": t["incident"],
                "cause": t["cause"],
                "line_ids": t["lines"],
                "lines": cited_lines(b, t["lines"]),
            }
        )
        c = t["corruption"]
        kind = c["type"]
        item = {
            "item_id": t["id"].replace("T", "C"),
            "kind": kind,
            "expected": EXPECTED[kind],
            "incident_id": t["incident"],
            "source": t["id"],
            "cause": c.get("cause", t["cause"]),
            "line_ids": t["lines"],
            "lines": cited_lines(b, t["lines"]),
        }
        if kind == "other_incident":
            other = by_id[c["from"]]
            if other["incident"] == t["incident"]:
                raise SystemExit(f"{t['id']}: other_incident must use another incident")
            item |= {
                "lines_from": other["incident"],
                "line_ids": other["lines"],
                "lines": cited_lines(bundles[other["incident"]], other["lines"]),
            }
        elif kind == "irrelevant_line":
            if set(c["lines"]) & set(t["lines"]) or set(c["lines"]) - known:
                raise SystemExit(f"{t['id']}: irrelevant lines must be other lines of the bundle")
            item |= {"line_ids": c["lines"], "lines": cited_lines(b, c["lines"])}
        elif item["cause"] == t["cause"]:
            raise SystemExit(f"{t['id']}: {kind} must change the claim")
        out.append(item)
    counts = Counter(i["kind"] for i in out)
    bad = {k: n for k, n in counts.items() if n != (30 if k == "true" else PER_TYPE)}
    if bad or len(out) != 60:
        raise SystemExit(f"benchmark shape wrong: {dict(counts)}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--show", action="store_true")
    args = ap.parse_args(argv)
    spec = yaml.safe_load((DIR / "spec.yaml").read_text(encoding="utf-8"))
    items = build(spec)
    text = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items)
    (DIR / "items.jsonl").write_text(text, encoding="utf-8", newline="\n")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    (DIR / "items.sha256").write_text(f"{digest}  items.jsonl\n", encoding="utf-8", newline="\n")
    if args.show:
        for i in items:
            print(f"--- {i['item_id']} {i['kind']} -> {i['expected']}\nCLAIM: {i['cause']}")
            print(i["lines"])
    print(f"{len(items)} items, {dict(Counter(i['kind'] for i in items))}; sha256 {digest[:16]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
