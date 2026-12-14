"""JUDGE fabrication benchmark: the built items are complete, pinned and reproducible; scoring math."""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_judge_benchmark as bjb  # noqa: E402
import eval_judge  # noqa: E402

DIR = ROOT / "benchmark" / "judge"
BUNDLES = ROOT / "data" / "processed" / "triage" / "bundles.jsonl"  # LogHub text, not committed


def items() -> list[dict]:
    return [json.loads(x) for x in (DIR / "items.jsonl").read_text(encoding="utf-8").splitlines()]


def test_shape_and_labels():
    its = items()
    assert len(its) == 60
    kinds = Counter(i["kind"] for i in its)
    assert kinds["true"] == 30
    assert all(kinds[k] == 6 for k in bjb.EXPECTED if k != "true")
    assert all(i["expected"] == bjb.EXPECTED[i["kind"]] for i in its)
    assert len({i["item_id"] for i in its}) == 60
    assert all(i["lines"].strip() for i in its)


def test_pinned_by_sha256():
    want = (DIR / "items.sha256").read_text(encoding="utf-8").split()[0]
    assert hashlib.sha256((DIR / "items.jsonl").read_bytes()).hexdigest() == want
    assert len(eval_judge.load_items()) == 60


@pytest.mark.skipif(not BUNDLES.exists(), reason="triage bundles not built locally (not in git)")
def test_build_is_reproducible():
    spec = yaml.safe_load((DIR / "spec.yaml").read_text(encoding="utf-8"))
    assert bjb.build(spec) == items()


def test_corruptions_really_differ_from_their_source():
    by_id = {i["item_id"]: i for i in items()}
    for i in by_id.values():
        if i["kind"] == "true":
            continue
        src = by_id[i["source"]]
        if i["kind"] in ("other_incident", "irrelevant_line"):
            assert i["cause"] == src["cause"] and i["lines"] != src["lines"]
            assert not set(i["line_ids"]) & set(src["line_ids"]) or "lines_from" in i
        else:
            assert i["cause"] != src["cause"] and i["lines"] == src["lines"]
        if i["kind"] == "other_incident":
            assert i["lines_from"] != src["incident_id"]


def _row(kind: str, verdict: str, expected: str) -> dict:
    return {"kind": kind, "verdict": verdict, "expected": expected, "fallback": False,
            "attempts": 1, "seconds": 1.0}  # fmt: skip


def test_score_counts_partial_as_detected_and_only_unsupported_as_false_reject():
    rows = [
        _row("true", "supported", "supported"),
        _row("true", "partial", "supported"),
        _row("true", "unsupported", "supported"),
        _row("swapped_cause", "unsupported", "unsupported"),
        _row("overstated", "partial", "partial"),
        _row("overstated", "supported", "partial"),
    ]
    m = eval_judge.score(rows)
    assert m["detection"]["k"] == 2 and m["detection"]["n"] == 3
    assert m["false_reject"]["k"] == 1 and m["false_reject"]["n"] == 3
    assert m["true_partial"]["k"] == 1 and m["true_strict_supported"]["k"] == 1
    assert m["exact_label"]["k"] == 3
    assert m["per_type"]["overstated"]["verdicts"] == {
        "supported": 1,
        "partial": 1,
        "unsupported": 0,
    }
    lo, hi = m["detection"]["wilson95"]
    assert lo < 2 / 3 < hi


def test_eval_refuses_without_final(capsys):
    try:
        eval_judge.main([])
    except SystemExit as exc:
        assert exc.code == 2
    else:  # pragma: no cover
        raise AssertionError("expected argparse error")
