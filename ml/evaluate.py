"""Evaluation checks for the cumulative health check (masterbook Appendix B.2, from Week 5).

    python ml/evaluate.py --check-only

Asserts the test-set policy from the ledger: every (dataset, model) has exactly one final test
evaluation. The metric code itself lives in app/ml/evaluate.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.ml.tracking import LEDGER, check_ledger, ledger_rows  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--check-only", action="store_true", help="only verify the test ledger")
    ap.parse_args(argv)
    if not LEDGER.exists():
        print("no test ledger yet (no final model evaluated)")
        return 0
    finals = check_ledger()
    repro = sum(r["purpose"] == "reproduction" for r in ledger_rows())
    print(
        f"test ledger OK: {len(finals)} final models, each evaluated once; "
        f"{repro} reproduction runs"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
