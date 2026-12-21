"""Benchmark runner (N1/N2): container events become log lines, per-process logs merge in order."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))

import run_all  # noqa: E402

NS = 1_765_000_000_123_000_000  # 2025-12-06 05:46:40.123 UTC


def ev(action: str, **attrs: str) -> dict:
    return {"Type": "container", "Action": action, "timeNano": NS,
            "Actor": {"Attributes": {"name": "lsdemo-app-1", **attrs}}}  # fmt: skip


def test_event_lines_use_the_shop_format_and_levels():
    assert run_all.event_line(ev("oom")) == (
        "2025-12-06 05:46:40.123 ERROR docker.events: container lsdemo-app-1 event=oom"
    )
    assert run_all.event_line(ev("die", exitCode="137")).endswith(
        "ERROR docker.events: container lsdemo-app-1 event=die exitCode=137"
    )
    assert " INFO docker.events: container lsdemo-app-1 event=die exitCode=0" in run_all.event_line(
        ev("die", exitCode="0")
    )
    assert run_all.event_line(ev("start")).endswith(
        "INFO docker.events: container lsdemo-app-1 event=start"
    )
    assert run_all.TS_LINE.match(run_all.event_line(ev("start")))


def test_records_keep_continuation_lines_with_their_line():
    text = (
        "2025-12-06 05:46:40.100 ERROR shop.db: boom\n"
        "Traceback (most recent call last):\n"
        "  File x\n"
        "2025-12-06 05:46:40.200 INFO shop.http: ok\n"
    )
    recs = run_all.records(text)
    assert len(recs) == 2 and recs[0].count("\n") == 2 and recs[1].endswith("ok")


def test_merge_orders_by_time_keeps_ties_in_file_order_and_moves_parts(tmp_path: Path):
    (tmp_path / "app.1.log").write_text(
        "2025-12-06 05:46:40.300 INFO uvicorn.error: Started parent process [1]\n", encoding="utf-8"
    )
    (tmp_path / "app.8.log").write_text(
        "2025-12-06 05:46:40.100 INFO shop.http: a\n"
        "2025-12-06 05:46:40.300 INFO shop.http: tie\n"
        "2025-12-06 05:46:40.500 ERROR shop.db: b\n"
        "  continuation\n",
        encoding="utf-8",
    )
    events = [run_all.event_line(ev("oom"))]  # 40.123
    n = run_all.merge_logs(tmp_path, events)
    out = (tmp_path / "app.log").read_text(encoding="utf-8").splitlines()
    assert n == 5
    assert [x[20:23] for x in out if run_all.TS_LINE.match(x)] == [
        "100",
        "123",
        "300",
        "300",
        "500",
    ]
    assert "uvicorn.error" in out[2] and "tie" in out[3]  # same ms: app.1.log before app.8.log
    assert out[-1] == "  continuation"
    assert not list(tmp_path.glob("app.*.log"))
    assert sorted(p.name for p in (tmp_path / "parts").iterdir()) == [
        "app.1.log",
        "app.8.log",
        "docker_events.log",
    ]


def test_clear_removes_a_previous_attempt(tmp_path: Path):
    (tmp_path / "app.log").write_text("x\n", encoding="utf-8")
    (tmp_path / "app.9.log").write_text("x\n", encoding="utf-8")
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "app.9.log").write_text("x\n", encoding="utf-8")
    run_all.clear(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_demo_bundles_join_the_triage_benchmark_with_gold_labels_and_own_splits(tmp_path: Path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import add_demo_triage as adt

    bundle = {
        "incident_id": "inc-0123456789ab",
        "window_start": "2027-03-08T10:00:00+00:00",
        "window_end": "2027-03-08T10:01:00+00:00",
        "n_sessions": 1,
        "session_ids": ["w:1"],
        "top_templates": [{"template": "x", "count": 1, "score": 1.0}],
        "lines": [{"id": 1, "text": "2027-03-08T10:00:02Z ERROR db: refused"}],
        "token_count": 20,
    }
    for unit, split, detected in (("db_down-r1", "dev", True), ("db_down-r3", "test", True),
                                  ("oom-r4", "test", False)):  # fmt: skip
        d = tmp_path / unit
        d.mkdir()
        gt = {"fault_id": unit.split("-")[0], "category": "dependency_failure", "unit": unit,
              "split": split}  # fmt: skip
        (d / "gt.json").write_text(json.dumps(gt), encoding="utf-8")
        if detected:
            b = bundle | {"incident_id": f"inc-{unit[-1]}123456789ab"[:16]}
            (d / "bundle.json").write_text(json.dumps({"bundle": b}), encoding="utf-8")
    items = adt.demo_items(tmp_path)
    assert [r["split"] for r, _ in items] == ["demo_dev", "demo_test"]  # the miss has no bundle
    r, raw = items[0]
    assert (r["source"], r["anchor_tag"], r["label"]) == ("DEMO", "db_down", "dependency_failure")
    assert json.loads(r["votes"]) == {"gold": "injected db_down-r1"}
    assert r["sha256"] == hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert json.loads(raw)["incident_id"] == r["incident_id"]
