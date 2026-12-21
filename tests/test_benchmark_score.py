"""benchmark/score.py: scoring rules of the fault-injection benchmark (N3), no model involved."""

from __future__ import annotations

import csv
import json
import sys

import pytest

from tests.conftest import ROOT

sys.path.insert(0, str(ROOT / "benchmark"))
import score  # noqa: E402


def row(unit: str, fault: str, causes: list[str], kept: list[str], **over) -> dict:  # type: ignore[no-untyped-def]
    hyps = [{"id": f"H{i}", "cause": c} for i, c in enumerate(causes, 1)]
    return {"unit": unit, "fault_id": fault, "run": 3, "split": "test", "config": "full",
            "category_true": score.FAULTS[fault].category, "detected": True, "state": "DONE",
            "category": score.FAULTS[fault].category, "seconds": 100.0,
            "hypotheses": hyps, "detective_first": hyps, "kept_ids": kept} | over  # fmt: skip


@pytest.fixture()
def where(tmp_path, monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(score, "OUT", tmp_path)
    monkeypatch.setattr(score, "OUTPUTS", tmp_path / "outputs")
    monkeypatch.setattr(score, "MANUAL", tmp_path / "manual.csv")
    monkeypatch.setattr(score, "DATA", tmp_path / "data")
    return tmp_path


def test_s01_top1_top3_use_judge_kept_hypotheses_in_rank_order() -> None:
    rows = [
        row("db_down-r3", "db_down", ["the postgres database was stopped", "x"], ["H1"]),
        # H1 wrong, H2 right: top-3 only
        row("oom-r3", "oom", ["slow disk", "worker killed: out of memory"], ["H1", "H2"]),
        # the right hypothesis was DROPPED by JUDGE: miss for full, hit for no_judge
        row("cpu_stress-r3", "cpu_stress", ["cpu starvation in the container"], []),
    ]
    m = score.score("test", "full", rows, {})
    assert (m["top1"]["k"], m["top3"]["k"], m["n"]) == (1, 2, 3)
    nj = score.score("test", "no_judge", rows, {})
    assert (nj["top1"]["k"], nj["top3"]["k"]) == (2, 3)


def test_s02_undetected_and_fallback_count_as_misses() -> None:
    rows = [
        row("db_down-r3", "db_down", ["postgres was stopped"], ["H1"]),
        {"unit": "oom-r3", "fault_id": "oom", "run": 3, "split": "test", "detected": False,
         "category_true": "resource_exhaustion", "state": "NOT_DETECTED"},
        row("oom-r4", "oom", ["out of memory"], [], state="FALLBACK", category=None),
    ]  # fmt: skip
    m = score.score("test", "full", rows, {})
    assert m["n"] == 3 and m["top1"]["k"] == 1 and m["category"]["k"] == 1
    assert m["detected"] == 2 and m["fallback"] == 1


def test_s03_manual_check_overrides_rubric_and_is_counted() -> None:
    rows = [row("db_down-r3", "db_down", ["database connections were refused"], ["H1"])]
    assert score.score("test", "full", rows, {})["top1"]["k"] == 1  # rubric: database + refus
    manual = {("test", "full", "db_down-r3", 1): False}  # reviewer: refused != server stopped
    m = score.score("test", "full", rows, manual)
    assert m["top1"]["k"] == 0 and m["manual_overrides_disagreeing_with_rubric"] == 1


def test_s04_wilson_matches_reference_values() -> None:
    assert score.wilson(0, 24) == [0.0, 0.138]
    assert score.wilson(12, 24) == [0.314, 0.686]
    assert score.wilson(24, 24) == [0.862, 1.0]


def test_s05_test_split_runs_once_and_needs_final(where) -> None:  # type: ignore[no-untyped-def]
    assert score.main(["--split", "test"]) == 2
    (where / "outputs").mkdir()
    score.out_path("test", "full").write_text("{}\n", encoding="utf-8")
    assert score.main(["--split", "test", "--final"]) == 2
    assert score.main(["--split", "test", "--final", "--config", "memory"]) == 2


def test_s06_manual_template_and_report_from_stored_outputs(where) -> None:  # type: ignore[no-untyped-def]
    (where / "outputs").mkdir()
    rows = [row("db_down-r3", "db_down", ["postgres stopped", "network delay"], ["H1", "H2"])]
    score.out_path("test", "full").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    assert score.write_manual_template() == 4  # full: 2 kept, no_judge: 2 first-answer
    assert score.write_manual_template() == 0  # idempotent: existing rows are kept
    with score.MANUAL.open(encoding="utf-8", newline="") as f:
        got = list(csv.DictReader(f))
    assert [r["rubric"] for r in got if r["config"] == "full"] == ["yes", "no"]
    res = score.report()
    assert res["results"]["test/full"]["top1"]["k"] == 1
    assert "test/scout_only" in res["results"]
    assert (where / "results.md").read_text(encoding="utf-8").startswith("# Fault-injection")
