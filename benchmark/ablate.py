"""Ablations on the 24 test incidents (N3): what each component contributes.

    python benchmark/ablate.py

(a) full pipeline and (b) no runbook retrieval are real runs (``benchmark/score.py --split test
--final [--config no_rag]``, each once; this script starts (b) if it is missing and (a) exists).
(c) no JUDGE filtering = DETECTIVE's first answer from run (a); (d) SCOUT only = category
accuracy from run (a). Re-running this script with both outputs present only rebuilds the tables
from the stored outputs (no model call).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))

import score  # noqa: E402

ORDER = ("full", "no_rag", "no_judge", "scout_only")


def cell(x: dict, n: int) -> str:
    return f"{x['k']}/{n} [{x['wilson95'][0]:.2f}, {x['wilson95'][1]:.2f}]"


def main() -> int:
    if not score.out_path("test", "full").exists():
        print("run the final configuration first: python benchmark/score.py --split test --final")
        return 2
    if not score.out_path("test", "no_rag").exists():
        score.main(["--split", "test", "--final", "--config", "no_rag"])
    res = score.report()
    print("| ablation (test, n = 24) | top-1 | top-3 | category |")
    print("|---|---|---|---|")
    for c in ORDER:
        m = res["results"].get(f"test/{c}")
        if m is None:
            continue
        t1 = "—" if c == "scout_only" else cell(m["top1"], m["n"])
        t3 = "—" if c == "scout_only" else cell(m["top3"], m["n"])
        print(f"| {c} | {t1} | {t3} | {cell(m['category'], m['n'])} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
