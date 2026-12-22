"""Week 15 (P0) load-test report: warm-up exclusion, steady throughput, percentiles, loss check."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import loadtest_report as lr  # noqa: E402


def ledger(n: int = 30, status_at: dict[int, int] | None = None, slow_warmup: bool = True) -> dict:
    status_at = status_at or {}
    reqs = []
    for seq in range(n):
        ms = 5000.0 if (slow_warmup and seq < 20) else 50.0 + seq  # warm-up is slow on purpose
        reqs.append(
            {
                "seq": seq,
                "t": 1000.0 + seq,
                "ms": ms,
                "status": status_at.get(seq, 202),
                "lines": 500,
            }
        )
    return {"run": "r1", "source": "locust-r1", "batch": 500, "requests": reqs}


def test_warmup_is_excluded_from_latency_and_throughput():
    s = lr.steady_stats(ledger(), warmup=20)
    assert s["requests_total"] == 30 and s["requests_steady"] == 10
    assert s["max_ms"] == 79.0  # none of the 5,000 ms warm-up requests
    # window: first steady start t=1020 to last steady end 1029 + 0.079 s
    assert s["window_s"] == pytest.approx(9.1, abs=0.05)
    assert s["lines_per_s"] == pytest.approx(10 * 500 / 9.079, rel=1e-3)


def test_failed_requests_count_as_errors_and_not_as_throughput():
    s = lr.steady_stats(ledger(status_at={25: 429, 26: 500}), warmup=20)
    assert s["error_rate"] == 0.2
    assert s["statuses_steady"] == {"202": 8, "429": 1, "500": 1}
    assert s["lines_per_s"] == pytest.approx(8 * 500 / 9.079, rel=1e-3)


def test_percentiles_use_nearest_rank():
    assert lr.percentile([float(i) for i in range(1, 101)], 95) == 95.0
    assert lr.percentile([10.0], 99) == 10.0


def test_only_acknowledged_batches_are_owed():
    acked = lr.acked_batches(ledger(n=3, status_at={1: 503}, slow_warmup=False))
    assert acked == {"r1-0": 500, "r1-2": 500}


def test_loss_check_finds_missing_and_short_batches():
    acked = {"r1-0": 500, "r1-1": 500, "r1-2": 500}
    ok = lr.loss_check(acked, {"r1-0": (500, 500), "r1-1": (500, 500), "r1-2": (500, 500)})
    assert ok["ok"] and ok["lost_lines"] == 0 and ok["acked_lines"] == 1500
    bad = lr.loss_check(acked, {"r1-0": (500, 500), "r1-1": (500, 499), "x": (500, 500)})
    assert not bad["ok"]
    assert bad["missing_batches"] == 1 and bad["stored_mismatch"] == 1
    assert bad["lost_lines"] == 501
    assert bad["unacked_but_stored_batches"] == 1  # stored after a client timeout: not a loss


def test_summary_reports_median_run_and_range():
    runs = [
        {
            "run": str(i),
            "lines_per_s": lps,
            "p50_ms": 40.0,
            "p95_ms": p95,
            "p99_ms": 1.0,
            "max_ms": 2.0,
            "error_rate": 0.0,
            "zero_loss": True,
            "meets_throughput": True,
            "meets_p95": p95 < 200,
        }
        for i, (lps, p95) in enumerate([(2400, 100.0), (2500, 110.0), (2300, 120.0)])
    ]
    s = lr.summarise(runs)
    assert s["median_run"] == "0" and s["median"]["lines_per_s"] == 2400
    # each metric has its own median: the median-throughput run (p95 100) is not the median p95
    assert s["median"]["p95_ms"] == 110.0
    assert s["range"]["p95_ms"] == [100.0, 120.0]
    assert s["p95_spread_vs_median"] == pytest.approx(20 / 110, abs=1e-3)
    assert s["all_zero_loss"] and s["all_meet_targets"]


def test_combine_summarises_per_run_reports_without_a_database(tmp_path):
    def run(name, lps, zero_loss):
        return {"run": name, "lines_per_s": lps, "p50_ms": 40.0, "p95_ms": 100.0, "p99_ms": 150.0,
                "max_ms": 300.0, "error_rate": 0.0, "zero_loss": zero_loss,
                "meets_throughput": True, "meets_p95": True}  # fmt: skip

    files = []
    for name, lps, ok in [("a", 2400, True), ("b", 2500, True), ("c", 2300, False)]:
        f = tmp_path / f"report_{name}.json"
        f.write_text(json.dumps({"runs": [run(name, lps, ok)]}), encoding="utf-8")
        files.append(str(f))
    out = tmp_path / "summary.json"
    code = lr.main([*files, "--combine", "--out", str(out)])
    summary = json.loads(out.read_text(encoding="utf-8"))["summary"]
    assert summary["runs"] == 3 and summary["median_run"] == "a"
    assert code == 1 and not summary["all_zero_loss"]  # one run lost data: the exit code says so
