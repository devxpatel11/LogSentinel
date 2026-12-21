"""Window detector for application logs without session ids (N0/N2: the demo shop).

The HDFS models of Weeks 5-8 score *sessions* (block ids). An application log such as the demo
shop's has no session key, so for it LogSentinel uses fixed time windows (30 s) and a detector
fitted ONLY on healthy traffic (the 30-minute normal reference run):

* template  = ``LEVEL component: message`` with variable parts masked (numbers, IPs, hex, ids,
  durations), so "GET /items status=200 12 ms" and "... 15 ms" are one template;
* a window is flagged when at least one rule fires (thresholds learnt from the healthy windows):
    novel     a template never seen in healthy traffic appears;
    errors    WARNING/ERROR/CRITICAL lines exceed the healthy maximum per window;
    volume    the window has fewer than half the healthy median number of lines (a dead or
              stalled service writes less, not more);
* score of a flagged window = 0.7 + 0.3 * min(1, evidence / 20), evidence = novel lines + excess
  error lines + 20 * missing-volume fraction; unflagged windows score their evidence / 100.
Consecutive flagged windows become one incident with the K1 grouping rule
(``app.incidents.bundle.group_incidents``) and one evidence bundle (``build_bundle``), so
everything after detection (SCOUT ... SCRIBE) is the same code as for HDFS/BGL.

Pure functions plus a JSON-serialisable model; no clock, no I/O except ``load``/``save``.
"""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.incidents.bundle import AnomalousSession, Event, Incident, Rarity, group_incidents

LINE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) (?P<level>[A-Z]+) "
    r"(?P<component>[\w.\-]+): (?P<msg>.*)$"
)
BAD_LEVELS = {"WARNING", "WARN", "ERROR", "CRITICAL", "FATAL"}
MASKS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"), "<UUID>"),
    (re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.])"), "<IP>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<HEX>"),
    (re.compile(r"(?<![\w])\d+(?:\.\d+)?(?=\s?(?:ms|s)\b)"), "<DUR>"),
    (re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?"), "<NUM>"),
]
WINDOW_S = 30


@dataclass(frozen=True)
class LogLine:
    ts: datetime
    level: str
    component: str
    message: str
    raw: str

    @property
    def template(self) -> str:
        return template_of(self.level, self.component, self.message)


def template_of(level: str, component: str, message: str) -> str:
    msg = message
    for rx, name in MASKS:
        msg = rx.sub(name, msg)
    return f"{level} {component}: {msg}"[:300]


def parse_lines(lines: Iterable[str]) -> Iterator[LogLine]:
    """Structured lines; a continuation line (traceback) is attached to the previous line."""
    prev: LogLine | None = None
    for raw in lines:
        raw = raw.rstrip("\r\n")
        m = LINE.match(raw)
        if m:
            if prev is not None:
                yield prev
            ts = datetime.strptime(m["ts"], "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=UTC)
            prev = LogLine(ts, m["level"], m["component"], m["msg"], raw)
        elif raw.strip() and prev is not None:  # kept in raw; the template uses line 1 only
            prev = LogLine(prev.ts, prev.level, prev.component, prev.message, f"{prev.raw}\n{raw}")
    if prev is not None:
        yield prev


def window_start(ts: datetime, size_s: int = WINDOW_S) -> datetime:
    epoch = int(ts.timestamp())
    return datetime.fromtimestamp(epoch - epoch % size_s, UTC)


def windows(lines: Iterable[LogLine], size_s: int = WINDOW_S) -> dict[datetime, list[LogLine]]:
    out: dict[datetime, list[LogLine]] = {}
    for ln in lines:
        out.setdefault(window_start(ln.ts, size_s), []).append(ln)
    return out


def fill_gaps(
    wins: dict[datetime, list[LogLine]], start: datetime, end: datetime, size_s: int = WINDOW_S
) -> dict[datetime, list[LogLine]]:
    """Every window between start and end, empty ones included (a silent service is a symptom)."""
    out, t = {}, window_start(start, size_s)
    while t <= end:
        out[t] = wins.get(t, [])
        t += timedelta(seconds=size_s)
    return out


@dataclass
class WindowModel:
    window_s: int = WINDOW_S
    template_counts: dict[str, int] = field(default_factory=dict)
    max_bad: int = 0
    median_volume: float = 0.0
    n_windows: int = 0

    @property
    def volume_floor(self) -> float:
        return 0.5 * self.median_volume

    def rarity(self) -> Rarity:
        return Rarity(self.template_counts)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> WindowModel:
        return cls(**json.loads(text))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json() + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> WindowModel:
        return cls.from_json(path.read_text(encoding="utf-8"))


def fit(lines: Iterable[LogLine], window_s: int = WINDOW_S, skip_edges: bool = True) -> WindowModel:
    """Learn the vocabulary and per-window limits from HEALTHY traffic only.

    The first and last window are partial (the capture starts and stops mid-window), so they are
    left out of the volume statistics."""
    lines = list(lines)
    wins = windows(lines, window_s)
    keys = sorted(wins)
    full = keys[1:-1] if skip_edges and len(keys) > 2 else keys
    if not full:
        raise ValueError("need at least one full healthy window")
    bad = [sum(ln.level in BAD_LEVELS for ln in wins[k]) for k in full]
    return WindowModel(
        window_s=window_s,
        template_counts=dict(Counter(ln.template for ln in lines)),
        max_bad=max(bad),
        median_volume=float(statistics.median(len(wins[k]) for k in full)),
        n_windows=len(full),
    )


@dataclass(frozen=True)
class WindowVerdict:
    start: datetime
    n_lines: int
    novel_lines: int
    bad_lines: int
    reasons: tuple[str, ...]
    score: float

    @property
    def flagged(self) -> bool:
        return bool(self.reasons)


def judge_window(model: WindowModel, start: datetime, lines: list[LogLine]) -> WindowVerdict:
    novel = sum(ln.template not in model.template_counts for ln in lines)
    bad = sum(ln.level in BAD_LEVELS for ln in lines)
    reasons = []
    if novel:
        reasons.append("novel")
    if bad > model.max_bad:
        reasons.append("errors")
    missing = 0.0
    if len(lines) < model.volume_floor:
        reasons.append("volume")
        missing = 1 - len(lines) / model.median_volume
    evidence = novel + max(0, bad - model.max_bad) + 20 * missing
    score = 0.7 + 0.3 * min(1.0, evidence / 20) if reasons else min(0.69, evidence / 100)
    return WindowVerdict(start, len(lines), novel, bad, tuple(reasons), round(score, 4))


def score_windows(
    model: WindowModel, lines: Iterable[LogLine], start: datetime | None = None,
    end: datetime | None = None,
) -> list[WindowVerdict]:  # fmt: skip
    lines = list(lines)
    wins = windows(lines, model.window_s)
    if not wins:
        return []
    first, last = start or min(wins), end or max(wins)
    return [
        judge_window(model, k, v) for k, v in fill_gaps(wins, first, last, model.window_s).items()
    ]


def detect_incidents(
    model: WindowModel,
    lines: Iterable[LogLine],
    prefix: str,
    start: datetime | None = None,
    end: datetime | None = None,
    gap: timedelta = timedelta(minutes=2),
    max_windows: int = 50,
) -> tuple[list[Incident], list[WindowVerdict]]:
    """Flagged windows -> incidents (K1 grouping); ``prefix`` keeps window ids unique per run.

    An empty flagged window (volume rule, nothing logged) has no line to show, so it contributes a
    synthetic note line only through its neighbours; it still counts for time-to-detection."""
    lines = list(lines)
    verdicts = score_windows(model, lines, start, end)
    wins = windows(lines, model.window_s)
    sessions = []
    for v in verdicts:
        evs = wins.get(v.start, [])
        if not v.flagged or not evs:
            continue
        events = tuple(Event(ln.ts, ln.raw.split("\n")[0], ln.template) for ln in evs)
        sid = f"{prefix}:w{v.start.strftime('%Y%m%dT%H%M%S')}"
        sessions.append(AnomalousSession(sid, v.score, events))
    incidents = group_incidents(sessions, model.rarity(), gap=gap)
    for inc in incidents:  # EvidenceBundle allows at most 50 session ids
        if len(inc.sessions) > max_windows:
            inc.sessions = sorted(inc.sessions, key=lambda s: (-s.score, s.start))[:max_windows]
    return incidents, verdicts
