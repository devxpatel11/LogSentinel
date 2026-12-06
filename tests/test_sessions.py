"""E1: session building (HDFS by block ID, BGL by windows) on small synthetic inputs, plus the
real-data count check when data/processed/HDFS/sessions_meta.json exists.

| ID  | Case                                         | Expected                                  |
|-----|----------------------------------------------|-------------------------------------------|
| S01 | HDFS line parsing                            | epoch seconds UTC + content               |
| S02 | malformed HDFS line                          | counted, skipped                          |
| S03 | line with two block IDs                      | event in both sessions; counted           |
| S04 | label join                                   | label from file; missing label counted    |
| S05 | session order and start time                 | log order; start = first event            |
| S06 | BGL windows                                  | 100 events each; alert -> label 1         |
| S07 | BGL tail shorter than a window               | dropped and counted                       |
| S08 | save/load round trip                         | identical arrays                          |
| S09 | REAL: sessions == block IDs in label file    | 575,061 and nothing unmatched             |
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from app.ml.sessions import SessionSet, bgl_split, block_ids, build_bgl, build_hdfs, hdfs_split

ROOT = Path(__file__).resolve().parents[1]
H = "081109 203615 148 INFO dfs.DataNode$PacketResponder: "


def test_s01_hdfs_split() -> None:
    ts, content = hdfs_split(H + "PacketResponder 1 for block blk_-1 terminating")
    assert ts == 1226262975  # 2008-11-09 20:36:15 UTC
    assert content == "PacketResponder 1 for block blk_-1 terminating"


def test_s02_malformed() -> None:
    assert hdfs_split("garbage") is None
    assert hdfs_split("99999x 203615 1 INFO a: b") is None
    sessions, stats = build_hdfs(["garbage", H + "x blk_1"], lambda c: 1, {"blk_1": 0})
    assert stats["malformed"] == 1 and len(sessions) == 1


def test_s03_multi_block_line() -> None:
    assert block_ids("ask to delete blk_1 blk_-2 blk_1") == ["blk_1", "blk_-2"]
    lines = [H + "a blk_1", H + "delete blk_1 blk_2", H + "b blk_2"]
    ids = {"a blk_1": 1, "delete blk_1 blk_2": 2, "b blk_2": 3}
    sessions, stats = build_hdfs(lines, ids.__getitem__, {"blk_1": 0, "blk_2": 1})
    seq = {k: sessions.sequence(i).tolist() for i, k in enumerate(sessions.keys)}
    assert seq == {"blk_1": [1, 2], "blk_2": [2, 3]}
    assert stats["multi_block_lines"] == 1


def test_s04_labels() -> None:
    sessions, stats = build_hdfs(
        [H + "a blk_1", H + "a blk_9"], lambda c: 1, {"blk_1": 1, "blk_5": 0}
    )
    assert dict(zip(sessions.keys.tolist(), sessions.label.tolist(), strict=True)) == {
        "blk_1": 1,
        "blk_9": 0,
    }
    assert stats["sessions_without_label"] == 1 and stats["labels_without_session"] == 1


def test_s05_start_is_first_event() -> None:
    later = "081109 203700 1 INFO x: "
    sessions, _ = build_hdfs([H + "a blk_1", later + "b blk_1"], lambda c: len(c), {})
    assert sessions.start.tolist() == [1226262975]
    assert sessions.sequence(0).tolist() == [len("a blk_1"), len("b blk_1")]


def bgl(alert: bool, ts: int, content: str = "instruction cache parity error corrected") -> str:
    label = "KERNDTLB" if alert else "-"
    return f"{label} {ts} 2005.06.03 R02 2005-06-03-15.42.50.363779 R02 RAS KERNEL INFO {content}"


def test_s06_bgl_windows() -> None:
    assert bgl_split(bgl(True, 5)) == (True, 5, "instruction cache parity error corrected")
    empty = "- 7 2005.07.08 R02 2005-07-08-16.48.34.004234 R02 RAS KERNEL FATAL"  # no message
    assert bgl_split(empty) == (False, 7, "")
    assert bgl_split("- 7 2005.07.08 R02") is None
    lines = [bgl(i == 150, 1000 + i) for i in range(300)]
    sessions, stats = build_bgl(lines, lambda c: 1, window=100)
    assert len(sessions) == 3 and sessions.label.tolist() == [0, 1, 0]
    assert sessions.start.tolist() == [1000, 1100, 1200]
    assert stats["alert_lines"] == 1


def test_s07_bgl_tail_dropped() -> None:
    sessions, stats = build_bgl([bgl(False, i) for i in range(250)], lambda c: 1, window=100)
    assert len(sessions) == 2 and stats["dropped_tail_events"] == 50


def test_s08_round_trip(tmp_path: Path) -> None:
    s = SessionSet.from_sequences(["a", "b"], [1, 2], [0, 1], [np.array([1, 2]), np.array([3])])
    s.save(tmp_path / "s.npz")
    t = SessionSet.load(tmp_path / "s.npz")
    for f in ("keys", "start", "label", "offsets", "events"):
        assert np.array_equal(getattr(s, f), getattr(t, f))


META = ROOT / "data" / "processed" / "HDFS" / "sessions_meta.json"


@pytest.mark.skipif(not META.exists(), reason="real HDFS sessions not built locally")
def test_s09_real_hdfs_sessions_equal_label_file() -> None:
    meta = json.loads(META.read_text(encoding="utf-8"))
    if meta.get("limit"):
        pytest.skip("sessions built from a --limit sample")
    assert meta["sessions"] == 575_061
    assert meta["sessions_without_label"] == 0 and meta["labels_without_session"] == 0
