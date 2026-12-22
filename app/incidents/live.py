"""Live incident detection: decision-model flags -> incidents -> analysis job (Week 15).

Until Week 15 the running stack stopped at scoring: incidents were created only by scripts (the
benchmark and the demo loader). ``detect_incidents`` closes that gap with the SAME deterministic
code the benchmark uses (K1 grouping and evidence bundles), so the live path and the evaluated
path agree. No language model is involved here.

1. candidates: sessions the active DECISION model flags (``flagged_sessions``) that belong to no
   incident yet (``incident_sessions``) and have *settled*, i.e. no event was received for
   ``quiet_s`` seconds (a still-growing session would give half a bundle);
2. per source: every stored event of each candidate (time, raw line, parser template); template
   rarity from the counts in the source's latest ``rarity_events`` events (bounded query);
3. ``group_incidents`` (gap ``gap_s``) and ``build_bundle`` (token budget); then one transaction
   per incident: ``create_incident`` plus one ``incident_sessions`` row per session;
4. after the commit, the analysis job is enqueued (the analysis sweeper retries a lost enqueue).

Bounded work (OWASP LLM06, Unbounded Consumption): at most ``max_new`` incidents per pass, no
pass while ``max_pending`` incidents are still waiting for analysis, and at most
``max_pending_per_source`` waiting incidents per source (Week 15 P2: one ingest key cannot fill the
analysis queue and make every other source wait); flagged sessions just wait.
Runs every ``incident_detect_interval_seconds`` in the analysis worker and on demand with
``python scripts/detect_incidents.py``. A session joins at most one incident: events that arrive
after its incident was created do not reopen it (documented limit, docs/ORCHESTRATOR.md).
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import String, bindparam, func, select, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Incident
from app.incidents.bundle import AnomalousSession, Event, Rarity, build_bundle, group_incidents

log = logging.getLogger(__name__)

# One array parameter, not one VALUES row per session: a load-test storm put >32k sessions into one
# incident, and 2 parameters per row passed PostgreSQL's 65,535 bind-parameter limit (Week 15 P1).
_LINK_SESSIONS = text(
    "INSERT INTO incident_sessions (session_key, incident_id) "
    "SELECT k, :i FROM unnest(:keys) AS k ON CONFLICT (session_key) DO NOTHING"
).bindparams(bindparam("keys", type_=ARRAY(String)))


@dataclass
class DetectResult:
    candidates: int = 0  # flagged sessions in no incident
    settled: int = 0  # ... of which no event arrived for quiet_s
    created: list[str] = field(default_factory=list)
    existing: int = 0  # incidents that already existed (same session set)
    skipped_reason: str | None = None


def _candidates(db: Session) -> dict[str, float]:
    from app.ml.registry import flagged_sessions

    flagged = flagged_sessions(db)
    if not flagged:
        return {}
    keys = [k for k, _, _ in flagged]
    sql = text("SELECT session_key FROM incident_sessions WHERE session_key = ANY(:k)")
    done = set(db.scalars(sql, {"k": keys}))
    return {k: s for k, s, _ in flagged if k not in done}


def _settled(db: Session, keys: list[str], quiet_s: int, now: datetime | None) -> dict[str, int]:
    """session key -> source id, for sessions whose newest event is older than quiet_s."""
    rows = db.execute(
        text(
            "SELECT se.session_key, max(e.received_at), min(e.source_id) FROM session_events se "
            "JOIN log_events e ON e.id = se.event_id WHERE se.session_key = ANY(:k) "
            "GROUP BY se.session_key"
        ),
        {"k": keys},
    ).all()
    cutoff = (now or db.scalar(select(func.now()))) - timedelta(seconds=quiet_s)
    return {k: int(src) for k, last, src in rows if last <= cutoff}


def _events(db: Session, keys: list[str]) -> dict[str, list[Event]]:
    out: dict[str, list[Event]] = defaultdict(list)
    rows = db.execute(
        text(
            "SELECT se.session_key, e.ts, e.raw_line, coalesce(t.text, e.raw_line) "
            "FROM session_events se JOIN log_events e ON e.id = se.event_id "
            "LEFT JOIN templates t ON t.id = e.template_id "
            "WHERE se.session_key = ANY(:k) ORDER BY se.session_key, e.id"
        ),
        {"k": keys},
    )
    for key, ts, line, template in rows:
        out[key].append(Event(ts, line, template))
    return out


def _rarity(db: Session, source_id: int, rarity_events: int) -> Rarity:
    rows = db.execute(
        text(
            "SELECT t.text, count(*) FROM (SELECT template_id FROM log_events "
            "WHERE source_id = :s AND template_id IS NOT NULL ORDER BY id DESC LIMIT :n) x "
            "JOIN templates t ON t.id = x.template_id GROUP BY t.text"
        ),
        {"s": source_id, "n": rarity_events},
    ).all()
    return Rarity({t: int(n) for t, n in rows})


def detect_incidents(
    sessions: sessionmaker[Session],
    *,
    quiet_s: int = 120,
    gap_s: int = 600,
    max_new: int = 20,
    max_pending: int = 50,
    max_pending_per_source: int = 10,
    rarity_events: int = 200_000,
    count_tokens: Callable[[str], int] | None = None,
    enqueue: Callable[[str], None] | None = None,
    now: datetime | None = None,
) -> DetectResult:
    res = DetectResult()
    with sessions() as db:
        waiting = db.scalar(select(func.count()).select_from(Incident).where(
            Incident.status.in_(("pending", "analysing"))))  # fmt: skip
        if waiting >= max_pending:
            res.skipped_reason = f"{waiting} incidents waiting for analysis (cap {max_pending})"
            log.warning("incident detection paused", extra={"fields": {"waiting": waiting}})
            return res
        cands = _candidates(db)
        res.candidates = len(cands)
        if not cands:
            return res
        settled = _settled(db, sorted(cands), quiet_s, now)
        res.settled = len(settled)
        if not settled:
            return res
        events = _events(db, sorted(settled))
        by_source: dict[int, list[AnomalousSession]] = defaultdict(list)
        for key, src in sorted(settled.items()):
            if events.get(key):
                by_source[src].append(AnomalousSession(key, cands[key], tuple(events[key])))
        plans = []
        for src, group in sorted(by_source.items()):
            rarity = _rarity(db, src, rarity_events)
            name = db.scalar(text("SELECT name FROM sources WHERE id = :s"), {"s": src})
            for inc in group_incidents(group, rarity, gap=timedelta(seconds=gap_s)):
                plans.append((max(s.score for s in inc.sessions), name, inc, rarity))
    if count_tokens is None:
        from app.llm.tokens import token_counter

        count_tokens = token_counter()
    from app.orchestrator.jobs import create_incident

    plans.sort(key=lambda p: (-p[0], p[2].incident_id))  # highest score first
    with sessions() as db:
        per_source: dict[str, int] = defaultdict(int)
        per_source.update(db.execute(
            select(Incident.source, func.count()).where(
                Incident.status.in_(("pending", "analysing"))).group_by(Incident.source)
        ).all())  # fmt: skip
    chosen = []
    for plan in plans:  # fairness: a source over its share waits, the others go ahead
        if per_source[plan[1]] < max_pending_per_source:
            chosen.append(plan)
            per_source[plan[1]] += 1
    room = max(0, min(max_new, max_pending - waiting))
    for score, source, inc, rarity in chosen[:room]:
        bundle = build_bundle(inc, rarity, count_tokens)
        with sessions() as db:
            created = create_incident(db, bundle, source, score)
            db.execute(_LINK_SESSIONS, {"keys": list(inc.session_ids), "i": bundle.incident_id})
            db.commit()
        if created:
            res.created.append(bundle.incident_id)
            if enqueue is not None:
                enqueue(bundle.incident_id)
        else:
            res.existing += 1
    if res.created:
        log.info("incidents created", extra={"fields": {"ids": res.created}})
    return res


def detect_forever(connection: Any, stop: threading.Event) -> None:
    """Analysis-worker thread: one detection pass every incident_detect_interval_seconds."""
    from app.core.config import get_settings
    from app.db.session import get_sessionmaker
    from app.orchestrator.jobs import enqueue_analysis

    s = get_settings()
    sessions = get_sessionmaker()
    counter = None
    while not stop.wait(s.incident_detect_interval_seconds):
        try:
            if counter is None:
                from app.llm.tokens import token_counter

                counter = token_counter()
            detect_incidents(
                sessions,
                quiet_s=s.incident_quiet_seconds,
                gap_s=s.incident_gap_seconds,
                max_new=s.incident_max_new_per_pass,
                max_pending=s.incident_max_pending,
                max_pending_per_source=s.incident_max_pending_per_source,
                count_tokens=counter,
                enqueue=(lambda i: enqueue_analysis(i, connection=connection))
                if s.analysis_enabled
                else None,
            )
        except Exception as exc:
            log.warning(
                "incident detection failed", extra={"fields": {"error": type(exc).__name__}}
            )
