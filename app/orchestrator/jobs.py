"""Incidents in Postgres and the RQ job that analyses them (M2).

* ``create_incident``: insert an incident with its bundle (``ON CONFLICT DO NOTHING``: the id is a
  hash of the session ids, so the same incident is never stored twice) and, if analysis is
  enabled, enqueue ``analyse_incident`` with job id ``analyse-<incident id>``.
* ``analyse_incident``: CLAIM the incident first (``UPDATE ... SET status='analysing' WHERE
  status='pending' OR (status='analysing' AND updated_at < now() - stale)``). A second delivery
  of the same job finds nothing to claim and returns ``skipped`` (at-least-once delivery made
  idempotent, like E0). A worker that crashed mid-analysis leaves a stale 'analysing' row that
  is reclaimed after ``stale_s``. The orchestrator runs with a ``DbRecorder`` (one
  incident_events row per transition, in order) and every LLM call is linked to the incident
  (llm_calls.incident_id). The final fields are written in one transaction.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Incident, IncidentEvent
from app.llm import client
from app.orchestrator.machine import Deps, Limits, Orchestrator, Outcome, State
from app.schemas import EvidenceBundle

log = logging.getLogger(__name__)
STALE_S = 1800  # an 'analysing' row untouched this long belongs to a dead worker


class DbRecorder:
    """One incident_events row per transition. Each step locks the incident row, takes the next
    sequence number from the table (not a counter kept in memory) and is written only while the
    incident is still 'analysing'. Week 15 (CRITIC chaos #3): after a database clock jump the
    sweeper can hand a live analysis to a second worker; the two then never collide on a sequence
    number, and nothing is appended after the first of them finished the incident."""

    def __init__(self, sessions: sessionmaker[Session], incident_id: str) -> None:
        self.sessions, self.incident_id = sessions, incident_id

    def transition(self, frm: State | None, to: State, detail: dict) -> None:
        with self.sessions() as db:
            status = db.scalar(
                select(Incident.status).where(Incident.id == self.incident_id).with_for_update()
            )
            if status != "analysing":  # another worker finished it: this run was superseded
                db.rollback()
                return
            seq = db.scalar(
                select(func.coalesce(func.max(IncidentEvent.seq), 0)).where(
                    IncidentEvent.incident_id == self.incident_id
                )
            )
            db.add(
                IncidentEvent(
                    incident_id=self.incident_id,
                    seq=int(seq or 0) + 1,
                    from_state=frm.value if frm else None,
                    to_state=to.value,
                    detail=detail,
                )
            )
            db.execute(
                text("UPDATE incidents SET updated_at = now() WHERE id = :i"),
                {"i": self.incident_id},
            )
            db.commit()


def create_incident(db: Session, bundle: EvidenceBundle, source: str, max_score: float) -> bool:
    """Insert (idempotent). Returns True if this call created the row."""
    row = {
        "id": bundle.incident_id,
        "source": source,
        "status": "pending",
        "window_start": bundle.window_start,
        "window_end": bundle.window_end,
        "n_sessions": bundle.n_sessions,
        "max_score": float(max_score),
        "bundle": bundle.model_dump(mode="json"),
    }
    res = db.execute(
        pg_insert(Incident).values(row).on_conflict_do_nothing().returning(Incident.id)
    )
    return res.scalar() is not None


def enqueue_analysis(
    incident_id: str, connection: Any = None, queue_name: str | None = None
) -> None:
    """Queue analyse_incident. Failure to enqueue is logged; the sweeper picks pending rows up."""
    from rq import Queue, Retry

    from app.core.config import get_settings
    from app.workers.queue import make_queue_connection

    s = get_settings()
    try:
        q = Queue(
            queue_name or s.analysis_queue_name, connection=connection or make_queue_connection(s)
        )
        q.enqueue_call(
            "app.orchestrator.jobs.analyse_incident",
            args=(incident_id,),
            job_id=f"analyse-{incident_id}",
            timeout=s.analysis_timeout_seconds + 120,
            retry=Retry(max=1, interval=[60]),
            result_ttl=24 * 3600,
            failure_ttl=7 * 24 * 3600,
        )
    except Exception as exc:
        log.warning(
            "could not enqueue analysis",
            extra={"fields": {"incident": incident_id, "error": type(exc).__name__}},
        )


def claim(sessions: sessionmaker[Session], incident_id: str, stale_s: int = STALE_S) -> dict | None:
    with sessions() as db:
        bundle = db.execute(
            text(
                "UPDATE incidents SET status = 'analysing', updated_at = now() WHERE id = :i AND "
                "(status = 'pending' OR (status = 'analysing' AND updated_at < now() - "
                "make_interval(secs => :s))) RETURNING bundle, max_score"
            ),
            {"i": incident_id, "s": stale_s},
        ).first()
        db.commit()
    return None if bundle is None else {"bundle": bundle[0], "max_score": bundle[1]}


def outcome_values(out: Outcome) -> dict[str, Any]:
    """The incident columns an outcome sets (JSON-ready; also stored by benchmark/score.py so a
    benchmark run can be loaded into the interface without calling the models again)."""
    values: dict[str, Any] = {
        "status": "done" if out.state == State.DONE else "fallback",
        "llm_status": out.llm_status,
        "analysis_ms": int(out.seconds * 1000),
        "category": out.scout.category.value if out.scout else None,
        "scout": out.scout.model_dump(mode="json") if out.scout else None,
        "hypotheses": [h.model_dump(mode="json") for h in out.detective.hypotheses]
        if out.detective
        else None,
        "verdicts": [v.model_dump(mode="json") for v in out.verdicts.verdicts]
        if out.verdicts
        else None,
        "runbook_ids": [c.id for c in out.chunks],
        "fallback_summary": out.fallback_summary,
    }
    if out.report is not None:
        values |= {
            "report_md": out.report.markdown,
            "report_source": out.report.source,
            "severity": out.report.severity.value,
            "title": out.report.title,
        }
    return values


def save_outcome(db: Session, incident_id: str, out: Outcome) -> bool:
    """Write the outcome only while the incident is still 'analysing': the first worker to finish
    wins and a superseded worker never overwrites it (see DbRecorder). True if written."""
    values = outcome_values(out) | {"updated_at": func.now()}
    n = (
        db.query(Incident)
        .filter(Incident.id == incident_id, Incident.status == "analysing")
        .update(values, synchronize_session=False)
    )
    return n == 1


def analyse_incident(
    incident_id: str,
    sessions: sessionmaker[Session] | None = None,
    deps: Deps | None = None,
    limits: Limits | None = None,
) -> dict:
    from app.core.config import get_settings

    if sessions is None:
        from app.db.session import get_sessionmaker

        sessions = get_sessionmaker()
    claimed = claim(sessions, incident_id)
    if claimed is None:
        return {"incident": incident_id, "status": "skipped"}
    bundle = EvidenceBundle.model_validate(claimed["bundle"])
    if deps is None:
        from app.rag.incident import RunbookRetriever

        try:
            retriever = RunbookRetriever.from_db(sessions)
            deps = Deps(retrieve=retriever.retrieve, use_scribe=get_settings().scribe_enabled)
        except Exception as exc:  # no runbooks / embeddings: analyse without them
            log.warning("retriever unavailable", extra={"fields": {"error": type(exc).__name__}})
            deps = Deps(use_scribe=get_settings().scribe_enabled)
    if limits is None:
        limits = Limits(incident_timeout_s=get_settings().analysis_timeout_seconds)
    token = client.current_incident.set(incident_id)
    try:
        out = Orchestrator(deps, limits, DbRecorder(sessions, incident_id)).run(
            bundle, float(claimed["max_score"])
        )
    finally:
        client.current_incident.reset(token)
    with sessions() as db:
        saved = save_outcome(db, incident_id, out)
        db.commit()
    result = {
        "incident": incident_id,
        "status": out.state.value if saved else "superseded",
        "llm_status": out.llm_status,
        "seconds": out.seconds,
        "at": datetime.now().isoformat(timespec="seconds"),
    }
    log.info("incident analysed", extra={"fields": result})
    return result
