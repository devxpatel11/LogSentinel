"""Sessions: the unit of analysis for anomaly detection (E1).

* HDFS: a session is every event that mentions one block ID, in log order (a line naming several
  blocks belongs to each of them). Labels come from LogHub's ``anomaly_label.csv`` (per block).
* BGL: no request ID, so the log is cut into fixed windows of ``window`` consecutive events; a
  window is anomalous if any of its lines is an alert (first field is not ``-``).

A ``SessionSet`` stores variable-length template-ID sequences compactly (one flat int32 array plus
offsets, like a CSR matrix) together with key, start time and label per session.
"""

from __future__ import annotations

import json
import re
from array import array
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

BLOCK_ID = re.compile(r"blk_-?\d+")


# ---- HDFS -----------------------------------------------------------------------------------
@lru_cache(maxsize=65536)
def _hdfs_epoch(stamp: str) -> int | None:
    """'081109203615' -> epoch seconds (UTC). Cached: thousands of lines share one second."""
    try:
        return int(datetime.strptime(stamp, "%y%m%d%H%M%S").replace(tzinfo=UTC).timestamp())
    except ValueError:
        return None


def hdfs_split(line: str) -> tuple[int, str] | None:
    """'081109 203615 148 INFO dfs.X: text' -> (epoch seconds UTC, text); None if malformed."""
    parts = line.rstrip("\n").split(" ", 5)
    if len(parts) < 6 or len(parts[0]) != 6 or len(parts[1]) != 6:
        return None
    ts = _hdfs_epoch(parts[0] + parts[1])
    return None if ts is None else (ts, parts[5])


def block_ids(content: str) -> list[str]:
    """Distinct block IDs of a line, in order of appearance."""
    return list(dict.fromkeys(BLOCK_ID.findall(content)))


# ---- BGL ------------------------------------------------------------------------------------
def bgl_split(line: str) -> tuple[bool, int, str] | None:
    """'- 1117838570 2005.06.03 node time node RAS KERNEL INFO content' -> (alert, ts, content).

    34,470 BGL lines (all normal) end after the level field with no message; they are real events
    and are kept with empty content, so window boundaries match the file.
    """
    parts = line.rstrip("\n").split(" ", 9)
    if len(parts) == 9:
        parts.append("")
    if len(parts) < 10:
        return None
    try:
        ts = int(parts[1])
    except ValueError:
        return None
    return parts[0] != "-", ts, parts[9]


# ---- container ------------------------------------------------------------------------------
@dataclass
class SessionSet:
    keys: np.ndarray  # str, one per session (block ID or window number)
    start: np.ndarray  # int64 epoch seconds of the first event
    label: np.ndarray  # int8, 1 = anomalous
    offsets: np.ndarray  # int64, len n+1; events of session i are events[offsets[i]:offsets[i+1]]
    events: np.ndarray  # int32 template IDs, all sessions concatenated

    def __len__(self) -> int:
        return len(self.keys)

    def sequence(self, i: int) -> np.ndarray:
        return self.events[self.offsets[i] : self.offsets[i + 1]]

    def lengths(self) -> np.ndarray:
        return np.diff(self.offsets)

    @classmethod
    def from_sequences(
        cls, keys: list[str], start: list[int], label: list[int], seqs: list
    ) -> SessionSet:
        lengths = np.fromiter((len(s) for s in seqs), dtype=np.int64, count=len(seqs))
        offsets = np.zeros(len(seqs) + 1, dtype=np.int64)
        np.cumsum(lengths, out=offsets[1:])
        events = np.empty(int(offsets[-1]), dtype=np.int32)
        for i, s in enumerate(seqs):
            events[offsets[i] : offsets[i + 1]] = s
        return cls(
            keys=np.asarray(keys, dtype=str),
            start=np.asarray(start, dtype=np.int64),
            label=np.asarray(label, dtype=np.int8),
            offsets=offsets,
            events=events,
        )

    def subset(self, idx: np.ndarray) -> SessionSet:
        seqs = [self.sequence(int(i)) for i in idx]
        return SessionSet.from_sequences(
            list(self.keys[idx]), list(self.start[idx]), list(self.label[idx]), seqs
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path, keys=self.keys, start=self.start, label=self.label,
            offsets=self.offsets, events=self.events,
        )  # fmt: skip

    @classmethod
    def load(cls, path: Path) -> SessionSet:
        with np.load(path, allow_pickle=False) as z:
            return cls(**{k: z[k] for k in ("keys", "start", "label", "offsets", "events")})


def build_hdfs(lines, parse, labels: dict[str, int]) -> tuple[SessionSet, dict]:  # type: ignore[no-untyped-def]
    """lines: iterable of raw HDFS lines; parse(content) -> template id; labels: block -> 0/1."""
    seqs: dict[str, array] = {}
    first: dict[str, int] = {}
    stats = {"lines": 0, "malformed": 0, "lines_without_block": 0, "multi_block_lines": 0}
    for line in lines:
        stats["lines"] += 1
        split = hdfs_split(line)
        if split is None:
            stats["malformed"] += 1
            continue
        ts, content = split
        tid = parse(content)
        blocks = block_ids(content)
        if not blocks:
            stats["lines_without_block"] += 1
        if len(blocks) > 1:
            stats["multi_block_lines"] += 1
        for b in blocks:
            seq = seqs.get(b)
            if seq is None:
                seq = seqs[b] = array("i")
                first[b] = ts
            seq.append(tid)
    keys = list(seqs)
    unlabelled = [k for k in keys if k not in labels]
    stats["sessions"] = len(keys)
    stats["sessions_without_label"] = len(unlabelled)
    stats["labels_without_session"] = len(set(labels) - set(seqs))
    sessions = SessionSet.from_sequences(
        keys, [first[k] for k in keys], [labels.get(k, 0) for k in keys], [seqs[k] for k in keys]
    )
    return sessions, stats


def build_bgl(lines, parse, window: int) -> tuple[SessionSet, dict]:  # type: ignore[no-untyped-def]
    """Fixed, non-overlapping windows of ``window`` consecutive events (file order)."""
    keys, start, label, seqs = [], [], [], []
    cur, cur_alert, cur_start = array("i"), False, 0
    stats = {"lines": 0, "malformed": 0, "alert_lines": 0}
    for line in lines:
        stats["lines"] += 1
        split = bgl_split(line)
        if split is None:
            stats["malformed"] += 1
            continue
        alert, ts, content = split
        stats["alert_lines"] += int(alert)
        if not cur:
            cur_start = ts
        cur.append(parse(content))
        cur_alert = cur_alert or alert
        if len(cur) == window:
            keys.append(f"w{len(keys)}")
            start.append(cur_start)
            label.append(int(cur_alert))
            seqs.append(cur)
            cur, cur_alert = array("i"), False
    stats["dropped_tail_events"] = len(cur)  # an incomplete last window is not a full session
    stats["sessions"] = len(keys)
    return SessionSet.from_sequences(keys, start, label, seqs), stats


def write_meta(path: Path, meta: dict) -> None:
    path.write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
