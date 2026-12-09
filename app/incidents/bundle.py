"""Incidents and evidence bundles, built deterministically (K1). No LLM anywhere in this file.

Grouping rule (written before the code, masterbook K1 step 1):
    Sort anomalous sessions by start time. A session joins the most recent open incident if
    (a) it starts at most ``gap`` after that incident's last event, and (b) it shares at least
    one RARE template with it. Otherwise it opens a new incident. A template is rare when it is
    at most ``rare_fraction`` of all events in the reference counts (training / history). A
    session with no rare template is matched on all its templates instead.

Line selection (step 2): one candidate per distinct template (repeats are collapsed into a
count), represented by its first line in the highest-scoring session that contains it. Priority:
    tier 0  the single rarest template of the incident (always kept)
    tier 1  the first error-like line of each session, highest session score first
    tier 2  other rare templates, rarest first
    tier 3  everything else, rarest first
ties broken by first timestamp, then template text. At most 40 lines are taken.

Budget (step 3): the rendered bundle is counted with the J0 tokenizer; the lowest-priority line
is dropped until the count fits (tier 0 is never dropped; if it alone does not fit, its text is
cut; if even that fails, ValueError). The "top templates" summary lists the kept lines' templates
(rarest first, at most 10), so it shrinks with the bundle. Lines are then put back in time order
and numbered 1..n.

Privacy (step 4): ``redact()`` (C2) runs on every line and template first; then every remaining
IPv4 address (private cluster addresses survive C2 on purpose) becomes a per-bundle pseudonym
``<IP-k>`` in order of first appearance, so "same node" is still visible without the address.

Purity (step 5): no clock, no randomness, no I/O; sorted inputs, total-order tie-breakers,
``incident_id`` = hash of the sorted session ids. Same input -> byte-identical JSON.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.core.redact import redact
from app.schemas import MAX_BUNDLE_LINES, EvidenceBundle

ERROR_LIKE = re.compile(
    r"(?i)\b(error|exception|fail(ed|ure)?|fatal|refused|timed? ?out|denied|cannot|unable|"
    r"killed|corrupt\w*|abort\w*|panic|no space|unreachable|reset)\b"
)
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
MAX_LINE_CHARS = 600
DEFAULT_BUDGET = 1500  # tokens; J0 decision (docs/LLM_NOTES.md)


@dataclass(frozen=True)
class Event:
    ts: datetime
    line: str
    template: str


@dataclass(frozen=True)
class AnomalousSession:
    session_id: str
    score: float
    events: tuple[Event, ...]

    @property
    def start(self) -> datetime:
        return min(e.ts for e in self.events)

    @property
    def end(self) -> datetime:
        return max(e.ts for e in self.events)


@dataclass
class Incident:
    sessions: list[AnomalousSession] = field(default_factory=list)
    templates: set[str] = field(default_factory=set)
    end: datetime | None = None

    @property
    def session_ids(self) -> list[str]:
        return sorted(s.session_id for s in self.sessions)

    @property
    def incident_id(self) -> str:
        digest = hashlib.sha256("\n".join(self.session_ids).encode()).hexdigest()
        return f"inc-{digest[:12]}"


class Rarity:
    """-log of a template's smoothed frequency in the reference counts (higher = rarer)."""

    def __init__(self, counts: Mapping[str, int], rare_fraction: float = 0.01) -> None:
        self.counts = counts
        self.total = sum(counts.values())
        self.vocab = len(counts) + 1
        self.rare_fraction = rare_fraction

    def score(self, template: str) -> float:
        return -math.log((self.counts.get(template, 0) + 1) / (self.total + self.vocab))

    def is_rare(self, template: str) -> bool:
        return self.counts.get(template, 0) <= self.rare_fraction * self.total


def group_incidents(
    sessions: Iterable[AnomalousSession], rarity: Rarity, gap: timedelta = timedelta(minutes=10)
) -> list[Incident]:
    ordered = sorted(sessions, key=lambda s: (s.start, s.session_id))
    incidents: list[Incident] = []
    for s in ordered:
        temps = {e.template for e in s.events}
        key = {t for t in temps if rarity.is_rare(t)} or temps
        target = None
        for inc in reversed(incidents):  # most recent open incident first
            if inc.end is not None and s.start - inc.end <= gap and key & inc.templates:
                target = inc
                break
        if target is None:
            target = Incident()
            incidents.append(target)
        target.sessions.append(s)
        target.templates |= temps
        target.end = max(target.end or s.end, s.end)
    return incidents


class _Pseudonyms:
    def __init__(self) -> None:
        self.names: dict[str, str] = {}

    def __call__(self, text: str) -> str:
        def sub(m: re.Match[str]) -> str:
            ip = m.group(0)
            if ip not in self.names:
                self.names[ip] = f"<IP-{len(self.names) + 1}>"
            return self.names[ip]

        return IPV4.sub(sub, text)


def clean(text: str, pseudo: _Pseudonyms) -> str:
    """Redact, pseudonymise IPs, strip control characters, cap the length."""
    text = pseudo(redact(text))
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    if len(text) > MAX_LINE_CHARS:
        text = text[: MAX_LINE_CHARS - 14] + " [truncated]"
    return text


def render(bundle: EvidenceBundle) -> str:
    """The bundle as the LLM sees it (also the text the budget is counted on)."""
    tops = "\n".join(f"- {t.template}: {t.count}, {t.score:.2f}" for t in bundle.top_templates)
    lines = "\n".join(
        f"[{ln.id}] {ln.text}" + (f"  (x{ln.repeats})" if ln.repeats > 1 else "")
        for ln in bundle.lines
    )
    return (
        f"Time window: {bundle.window_start.isoformat()} to {bundle.window_end.isoformat()}\n"
        f"Anomalous sessions: {bundle.n_sessions}\n"
        f"Top templates (template: count, score):\n{tops}\n"
        f"<<<LOGS\n{lines}\nLOGS>>>"
    )


def build_bundle(
    incident: Incident,
    rarity: Rarity,
    count_tokens: Callable[[str], int],
    budget: int = DEFAULT_BUDGET,
    max_lines: int = MAX_BUNDLE_LINES,
) -> EvidenceBundle:
    if not incident.sessions:
        raise ValueError("an incident needs at least one session")
    by_score = sorted(incident.sessions, key=lambda s: (-s.score, s.start, s.session_id))
    events = [(e, s) for s in by_score for e in sorted(s.events, key=lambda e: (e.ts, e.line))]
    counts: dict[str, int] = {}
    rep: dict[str, Event] = {}
    rep_session: dict[str, str] = {}
    for e, s in events:  # representative = first line in the highest-scoring session
        counts[e.template] = counts.get(e.template, 0) + 1
        if e.template not in rep:
            rep[e.template], rep_session[e.template] = e, s.session_id
    first_error = []
    for s in by_score:
        err = next((e for e in sorted(s.events, key=lambda e: (e.ts, e.line))
                    if ERROR_LIKE.search(e.line)), None)  # fmt: skip
        if err is not None and err.template not in first_error:
            first_error.append(err.template)
    rarest = max(counts, key=lambda t: (rarity.score(t), -rep[t].ts.timestamp(), t))

    def priority(t: str) -> tuple:
        if t == rarest:
            tier = 0
        elif t in first_error:
            tier = 1
        elif rarity.is_rare(t):
            tier = 2
        else:
            tier = 3
        sub = first_error.index(t) if tier == 1 else 0
        return (tier, sub, -rarity.score(t), rep[t].ts, t)

    chosen = sorted(counts, key=priority)[:max_lines]
    window = (min(e.ts for e, _ in events), max(e.ts for e, _ in events))
    session_ids = incident.session_ids

    def make(templates: list[str], cut: int | None = None) -> EvidenceBundle:
        p = _Pseudonyms()
        # summary of the KEPT lines only, so it shrinks with the budget instead of crowding out
        # evidence (counts still cover the whole incident)
        tops = sorted(templates, key=lambda t: (-rarity.score(t), -counts[t], t))[:10]
        in_time = sorted(templates, key=lambda t: (rep[t].ts, t))
        lines = []
        for i, t in enumerate(in_time, start=1):
            text = clean(rep[t].line, p)
            if cut is not None and t == rarest:
                text = text[:cut] + " [truncated]"
            lines.append({"id": i, "text": text, "session_id": rep_session[t],
                          "repeats": counts[t]})  # fmt: skip
        data = {
            "incident_id": incident.incident_id,
            "window_start": window[0], "window_end": window[1],
            "n_sessions": len(session_ids), "session_ids": session_ids[:50],
            "top_templates": [{"template": clean(t, p)[:300], "count": counts[t],
                               "score": round(rarity.score(t), 3)} for t in tops],
            "lines": lines, "token_count": 1,
        }  # fmt: skip
        b = EvidenceBundle.model_validate(data)
        return b.model_copy(update={"token_count": count_tokens(render(b))})

    bundle = make(chosen)
    while bundle.token_count > budget and len(chosen) > 1:
        chosen = chosen[:-1]  # drop the lowest-priority line (tier 0 is first, never dropped)
        bundle = make(chosen)
    cut = MAX_LINE_CHARS
    while bundle.token_count > budget and cut > 40:  # only the rarest line is left
        cut //= 2
        bundle = make(chosen, cut=cut)
    if bundle.token_count > budget:
        raise ValueError(f"budget {budget} is too small for one evidence line "
                         f"({bundle.token_count} tokens)")  # fmt: skip
    return bundle


def bundle_json(bundle: EvidenceBundle) -> bytes:
    """Canonical bytes (sorted keys, fixed separators): the determinism tests compare these."""
    import json

    return json.dumps(bundle.model_dump(mode="json"), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")  # fmt: skip
