"""Fault catalogue and keyword rubric of the fault-injection benchmark (N1/N2); no Docker needed."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "demo"))
sys.path.insert(0, str(ROOT / "benchmark"))

import faults  # noqa: E402
import run_all  # noqa: E402

from app.schemas import Category  # noqa: E402


def test_eight_faults_with_taxonomy_categories():
    assert len(faults.FAULTS) == 8
    assert all(Category(f.category) for f in faults.FAULTS.values())
    assert {f.category for f in faults.FAULTS.values()} == {
        "dependency_failure",
        "resource_exhaustion",
        "network",
        "storage",
        "configuration",
    }


def test_expected_cause_satisfies_its_own_rubric():
    for f in faults.FAULTS.values():
        assert f.matches(f.expected_cause), f.fault_id


def test_rubric_rejects_wrong_or_vague_causes():
    m = {k: f.matches for k, f in faults.FAULTS.items()}
    assert not m["pool_exhaust"]("database connections timed out")  # must name the pool
    assert m["pool_exhaust"]("the SQLAlchemy connection pool was exhausted (QueuePool limit)")
    assert not m["oom"]("a worker process was killed")  # killed, but why?
    assert m["oom"]("the container ran out of memory and the kernel OOM-killed the worker")
    assert not m["dep_5xx"]("the database returned errors")
    assert m["dep_5xx"]("the pricing service answered HTTP 503")
    assert not m["cpu_stress"]("requests were slow")


def test_split_rule():
    assert [run_all.split_of(r) for r in range(1, 6)] == ["dev", "dev", "test", "test", "test"]
