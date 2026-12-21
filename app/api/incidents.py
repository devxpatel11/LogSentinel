"""Read API for incidents and the feedback endpoint (O0).

    GET  /v1/incidents                     filters: status, category, since, until; cursor pages
    GET  /v1/incidents/{id}                evidence lines, hypotheses with JUDGE verdicts, report
    POST /v1/incidents/{id}/feedback       label correct | incorrect | unsure, note <= 500 chars
    GET  /v1/models                        served model versions and the LLM model of each role

Every response model is explicit, so internal fields never leak: no prompts, no API keys or key
hashes, no raw LLM call records. Pagination: newest first, ordered by (created_at, id); the
cursor is an opaque base64url token of the last row's (created_at, id) and the page size is at
most 100. A tampered or malformed cursor is a 400 ``invalid_cursor``.
Feedback: one row per (incident, hypothesis, API key); answering again replaces the earlier
label (200 instead of 201), so a person can change their mind but cannot stuff the ballot.
"""

from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import DbSession, RateLimitedKey
from app.core.errors import ApiError
from app.db.models import Feedback, Incident, IncidentEvent
from app.schemas import Category

router = APIRouter(prefix="/v1", tags=["incidents"])
MAX_PAGE = 100
IncidentId = Annotated[str, Path(pattern=r"^inc-[0-9a-f]{12}$")]


class Status(StrEnum):
    pending = "pending"
    analysing = "analysing"
    done = "done"
    fallback = "fallback"


class FeedbackLabel(StrEnum):
    correct = "correct"
    incorrect = "incorrect"
    unsure = "unsure"


class IncidentSummary(BaseModel):
    id: str
    source: str
    status: str
    llm_status: str | None
    category: str | None
    severity: str | None
    title: str | None
    window_start: datetime
    window_end: datetime
    n_sessions: int
    max_score: float
    verified_cause: bool = Field(description="At least one hypothesis kept by JUDGE.")
    created_at: datetime


class IncidentPage(BaseModel):
    items: list[IncidentSummary]
    next_cursor: str | None = Field(
        description="Pass as ?cursor= for the next page; null at the end."
    )


class EvidenceLineOut(BaseModel):
    id: int
    text: str
    repeats: int
    withheld: bool = Field(description="Shown to the models only as a placeholder (K4 guard).")


class HypothesisOut(BaseModel):
    id: str
    cause: str
    confidence: float
    evidence_line_ids: list[int]
    runbook_chunk_ids: list[str]
    verdict: Literal["supported", "partial", "unsupported"] | None = Field(
        description="JUDGE's verdict; null when JUDGE did not run (analysis incomplete)."
    )
    verdict_reason: str | None
    kept: bool = Field(description="False when JUDGE found it unsupported (dropped).")
    judge_fallback: bool = Field(description="JUDGE gave no valid verdict; treated as unsupported.")


class TraceStep(BaseModel):
    seq: int
    from_state: str | None
    to_state: str
    at: datetime


class IncidentDetail(IncidentSummary):
    lines: list[EvidenceLineOut]
    key_line_ids: list[int]
    hypotheses: list[HypothesisOut]
    runbook_ids: list[str]
    report_markdown: str | None
    report_source: Literal["scribe", "deterministic"] | None
    fallback_summary: str | None
    analysis_ms: int | None
    trace: list[TraceStep]


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hypothesis_id: Literal["H1", "H2", "H3"] | None = Field(
        default=None, description="Null = feedback on the incident as a whole."
    )
    label: FeedbackLabel
    note: str | None = Field(default=None, max_length=500)


class FeedbackOut(BaseModel):
    id: int
    incident_id: str
    hypothesis_id: str | None
    label: FeedbackLabel
    note: str | None
    created_at: datetime
    updated_at: datetime
    replaced_earlier: bool = Field(description="True when this key had answered before.")


class ServedModel(BaseModel):
    name: str
    version: int
    created_at: datetime


class LlmRole(BaseModel):
    role: str
    model: str


class ModelsInfo(BaseModel):
    detectors: list[ServedModel]
    llm_roles: list[LlmRole]
    embedding_model: str


# ---- helpers -------------------------------------------------------------------------------------
def encode_cursor(created_at: datetime, incident_id: str) -> str:
    raw = json.dumps([created_at.isoformat(), incident_id]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        ts, iid = json.loads(raw)
        if not isinstance(iid, str) or not iid.startswith("inc-"):
            raise ValueError
        return datetime.fromisoformat(ts), iid
    except (ValueError, TypeError, binascii.Error, json.JSONDecodeError):
        raise ApiError(400, "invalid_cursor", "The cursor is not valid.") from None


def verified(row: Incident) -> bool:
    return any(v.get("verdict") in ("supported", "partial") for v in (row.verdicts or []))


def summary(row: Incident) -> IncidentSummary:
    return IncidentSummary(
        id=row.id, source=row.source, status=row.status, llm_status=row.llm_status,
        category=row.category, severity=row.severity, title=row.title,
        window_start=row.window_start, window_end=row.window_end, n_sessions=row.n_sessions,
        max_score=row.max_score, verified_cause=verified(row), created_at=row.created_at,
    )  # fmt: skip


def hypotheses(row: Incident) -> list[HypothesisOut]:
    verdicts = {v["hypothesis_id"]: v for v in (row.verdicts or [])}
    out = []
    for h in row.hypotheses or []:
        v = verdicts.get(h["id"])
        out.append(HypothesisOut(
            id=h["id"], cause=h["cause"], confidence=h["confidence"],
            evidence_line_ids=h["evidence_line_ids"], runbook_chunk_ids=h["runbook_chunk_ids"],
            verdict=v["verdict"] if v else None, verdict_reason=v["reason"] if v else None,
            kept=(v is None) or v["verdict"] != "unsupported",
            judge_fallback=bool(v and v.get("fallback")),
        ))  # fmt: skip
    order = {"supported": 0, "partial": 1, None: 2, "unsupported": 3}
    return sorted(out, key=lambda h: (order[h.verdict], h.id))


def detail(db: DbSession, row: Incident) -> IncidentDetail:
    scout = row.scout or {}
    withheld = set(scout.get("withheld_line_ids", []))
    lines = [
        EvidenceLineOut(
            id=ln["id"],
            text=ln["text"],
            repeats=ln.get("repeats", 1),
            withheld=ln["id"] in withheld,
        )  # fmt: skip
        for ln in row.bundle.get("lines", [])
    ]
    trace = db.scalars(select(IncidentEvent).where(IncidentEvent.incident_id == row.id)
                       .order_by(IncidentEvent.seq)).all()  # fmt: skip
    return IncidentDetail(
        **summary(row).model_dump(),
        lines=lines,
        key_line_ids=scout.get("key_line_ids", []),
        hypotheses=hypotheses(row),
        runbook_ids=row.runbook_ids or [],
        report_markdown=row.report_md,
        report_source=row.report_source,
        fallback_summary=row.fallback_summary,
        analysis_ms=row.analysis_ms,
        trace=[
            TraceStep(seq=e.seq, from_state=e.from_state, to_state=e.to_state, at=e.at)
            for e in trace
        ],  # fmt: skip
    )


def list_incidents(db, status=None, category=None, since=None, until=None, limit=20, cursor=None):  # type: ignore[no-untyped-def]
    """Shared by the API and the web pages."""
    stmt = select(Incident)
    if status:
        stmt = stmt.where(Incident.status == status)
    if category:
        stmt = stmt.where(Incident.category == category)
    if since:
        stmt = stmt.where(Incident.window_end >= since)
    if until:
        stmt = stmt.where(Incident.window_start <= until)
    if cursor:
        ts, iid = decode_cursor(cursor)
        stmt = stmt.where(or_(Incident.created_at < ts,
                              and_(Incident.created_at == ts, Incident.id < iid)))  # fmt: skip
    rows = db.scalars(stmt.order_by(Incident.created_at.desc(), Incident.id.desc())
                      .limit(limit + 1)).all()  # fmt: skip
    more = len(rows) > limit
    rows = rows[:limit]
    nxt = encode_cursor(rows[-1].created_at, rows[-1].id) if more and rows else None
    return rows, nxt


def get_incident(db, incident_id: str) -> Incident:  # type: ignore[no-untyped-def]
    row = db.get(Incident, incident_id)
    if row is None:
        raise ApiError(404, "not_found", "No incident with this id.")
    return row


def save_feedback(db, incident: Incident, body: FeedbackIn, api_key_id: int) -> FeedbackOut:  # type: ignore[no-untyped-def]
    hyp = body.hypothesis_id or ""
    if hyp and hyp not in {h["id"] for h in incident.hypotheses or []}:
        raise ApiError(422, "unknown_hypothesis", "This incident has no such hypothesis.")
    existed = db.scalar(select(func.count()).select_from(Feedback).where(
        Feedback.incident_id == incident.id, Feedback.hypothesis_id == hyp,
        Feedback.api_key_id == api_key_id)) > 0  # fmt: skip
    note = (body.note or "").strip() or None  # blank = no note, as in the web form
    stmt = pg_insert(Feedback).values(incident_id=incident.id, hypothesis_id=hyp,
                                      label=body.label.value, note=note,
                                      api_key_id=api_key_id)  # fmt: skip
    stmt = stmt.on_conflict_do_update(
        constraint="uq_feedback_incident_hyp_key",
        set_={"label": stmt.excluded.label, "note": stmt.excluded.note, "updated_at": func.now(),
              "reviewed_label": None, "reviewed_at": None},  # a changed answer needs a new review
    ).returning(Feedback)  # fmt: skip
    fb = db.scalars(stmt).one()
    db.commit()
    return FeedbackOut(id=fb.id, incident_id=fb.incident_id, hypothesis_id=fb.hypothesis_id or None,
                       label=FeedbackLabel(fb.label), note=fb.note, created_at=fb.created_at,
                       updated_at=fb.updated_at, replaced_earlier=existed)  # fmt: skip


# ---- routes --------------------------------------------------------------------------------------
@router.get(
    "/incidents",
    response_model=IncidentPage,
    summary="List incidents, newest first (cursor pagination)",
    responses={
        400: {"description": "Invalid cursor"},
        401: {"description": "Missing, unknown or revoked API key"},
        429: {"description": "Rate limit exceeded; see Retry-After"},
        422: {"description": "Invalid filter value or limit outside 1..100"},
    },
)
def get_incidents(
    db: DbSession,
    _key: RateLimitedKey,
    status: Status | None = None,
    category: Category | None = None,
    since: Annotated[datetime | None, Query(description="Window ends at/after this.")] = None,
    until: Annotated[datetime | None, Query(description="Window starts at/before this.")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 20,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> IncidentPage:
    rows, nxt = list_incidents(db, status and status.value, category and category.value, since,
                               until, limit, cursor)  # fmt: skip
    return IncidentPage(items=[summary(r) for r in rows], next_cursor=nxt)


@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentDetail,
    summary="One incident: bundle, hypotheses with verdicts, report, timeline",
    responses={
        401: {"description": "Missing, unknown or revoked API key"},
        429: {"description": "Rate limit exceeded; see Retry-After"},
        404: {"description": "No such incident"},
        422: {"description": "Malformed incident id"},
    },
)
def get_incident_detail(
    incident_id: IncidentId, db: DbSession, _key: RateLimitedKey
) -> IncidentDetail:
    return detail(db, get_incident(db, incident_id))


@router.post(
    "/incidents/{incident_id}/feedback",
    response_model=FeedbackOut,
    status_code=201,
    summary="Record (or replace) this key's feedback on an incident or one hypothesis",
    responses={
        200: {"description": "Earlier feedback from the same key was replaced"},
        401: {"description": "Missing, unknown or revoked API key"},
        429: {"description": "Rate limit exceeded; see Retry-After"},
        404: {"description": "No such incident"},
        422: {"description": "Invalid body, or a hypothesis id the incident does not have"},
    },
)
def post_feedback(
    incident_id: IncidentId, body: FeedbackIn, db: DbSession, key: RateLimitedKey,
    response: Response,
) -> FeedbackOut:  # fmt: skip
    out = save_feedback(db, get_incident(db, incident_id), body, key.id)
    if out.replaced_earlier:
        response.status_code = 200
    return out


@router.get(
    "/models",
    response_model=ModelsInfo,
    summary="Active detector versions, the LLM per role and the embedding model",
    responses={
        401: {"description": "Missing, unknown or revoked API key"},
        429: {"description": "Rate limit exceeded; see Retry-After"},
    },
)
def get_models(db: DbSession, _key: RateLimitedKey) -> ModelsInfo:
    from app.db.models import ModelVersion
    from app.llm.config import get_models_config

    rows = db.scalars(select(ModelVersion).where(ModelVersion.active)
                      .order_by(ModelVersion.name)).all()  # fmt: skip
    cfg = get_models_config()
    return ModelsInfo(
        detectors=[
            ServedModel(name=r.name, version=r.version, created_at=r.created_at) for r in rows
        ],
        llm_roles=[LlmRole(role=k, model=v.model.split("/", 1)[-1]) for k, v in cfg.roles.items()],
        embedding_model=cfg.embeddings.model,
    )
