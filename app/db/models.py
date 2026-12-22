"""Core tables (B2). Every timestamp is timezone-aware (TIMESTAMPTZ) and stored in UTC.

Most frequent queries and the index that serves each:
- look up an API key by hash on every request      -> unique index on api_keys.key_hash
- find/create the source of a key by name          -> unique (api_key_id, name) on sources
- refuse a duplicate event of a resent batch       -> unique (source_id, idempotency_key)
- read events of a time range (sessions, Week 4)   -> index on log_events.ts
- map a parser cluster to its template id (D3)     -> unique (parser, cluster_id) on templates
- answer a resent batch with its first ack (C1)    -> unique (source_id, idempotency_key)
                                                      on ingest_batches
- worker: events of one batch (E0)                 -> index on log_events.batch_id
- sweeper: batches not yet processed (E0/E3)       -> partial index on ingest_batches.created_at
                                                      WHERE processed_at IS NULL
- the active version of a model (I2)               -> partial unique index on model_versions.name
                                                      WHERE active
- events of one session, sessions of a batch (I2)  -> PK (session_key, event_id) on session_events
                                                      + index on session_events.event_id
- latest score of a session per model version (I2) -> unique (session_key, model_version_id)
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _now_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # SHA-256 hex digest of the key; the raw key is never stored (C0).
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = _now_column()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sources: Mapped[list[Source]] = relationship(back_populates="api_key")


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (UniqueConstraint("api_key_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    api_key_id: Mapped[int] = mapped_column(
        ForeignKey("api_keys.id", ondelete="RESTRICT"), nullable=False
    )

    api_key: Mapped[ApiKey] = relationship(back_populates="sources")


class LogEvent(Base):
    __tablename__ = "log_events"
    __table_args__ = (
        # A resent batch must not store its events twice (C1 derives one key per event).
        UniqueConstraint("source_id", "idempotency_key"),
        Index("ix_log_events_ts", "ts"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), nullable=False
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # 8 KB limit is enforced in the API in bytes; 8192 characters is therefore always enough.
    raw_line: Mapped[str] = mapped_column(String(8192), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    received_at: Mapped[datetime] = _now_column()
    # E0: which accepted batch the event came in (NULL for rows written before Week 4) and the
    # template the worker assigned (NULL until process_batch has run for the batch).
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ingest_batches.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("templates.id", ondelete="RESTRICT"), nullable=True
    )


class IngestBatch(Base):
    """One row per accepted batch: the original acknowledgement for idempotent replays (C1)."""

    __tablename__ = "ingest_batches"
    __table_args__ = (
        UniqueConstraint("source_id", "idempotency_key"),
        Index(
            "ix_ingest_batches_unprocessed",
            "created_at",
            postgresql_where=text("processed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # the batch_id returned
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="RESTRICT"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    # SHA-256 of the canonical request: same key + different payload -> 409, not a silent replay.
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    accepted: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _now_column()
    # E0: set once by the worker when every event has a template_id ("processed" != "accepted").
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # E0/E3: how many times process_batch started on this batch; a batch that keeps failing
    # (poison) stops being requeued by the sweeper after MAX_ATTEMPTS.
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class Template(Base):
    """A log template mined by a parser (D3). id is the stable template_id used downstream.

    (parser, cluster_id) identifies the parser's cluster; when the cluster's template generalises
    (``a 1`` -> ``a <*>``) the row's text is updated in place, so the template_id never changes.
    """

    __tablename__ = "templates"
    __table_args__ = (UniqueConstraint("parser", "cluster_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    first_seen: Mapped[datetime] = _now_column()
    # 'own' or 'drain3'; 'legacy' for rows written before D3 (none expected).
    parser: Mapped[str] = mapped_column(String(20), nullable=False, server_default="legacy")
    cluster_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = _now_column()


class ParserState(Base):
    """Latest snapshot of a parser's learned state (tree + clusters), one row per parser (D3)."""

    __tablename__ = "parser_state"

    parser: Mapped[str] = mapped_column(String(20), primary_key=True)
    state: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    updated_at: Mapped[datetime] = _now_column()


class LlmCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    error: Mapped[str | None] = mapped_column(String(60), nullable=True)  # exception type (J2)
    # M2: the incident the call belonged to (NULL for calls outside the orchestrator)
    incident_id: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    created_at: Mapped[datetime] = _now_column()


class ModelVersion(Base):
    """A saved model artefact (I2). At most one active version per name (partial unique index)."""

    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_model_versions_name_version"),
        Index(
            "ux_model_versions_one_active",
            "name",
            unique=True,
            postgresql_where=text("active"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    path: Mapped[str] = mapped_column(String(300), nullable=False)  # relative to MODEL_DIR
    artefact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    data_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = _now_column()
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class SessionEvent(Base):
    """Event -> session membership (I2). An HDFS line naming several blocks belongs to each."""

    __tablename__ = "session_events"
    __table_args__ = (Index("ix_session_events_event_id", "event_id"),)

    session_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("log_events.id", ondelete="CASCADE"), primary_key=True
    )


class AnomalyScore(Base):
    """Latest score of a session under one model version (upserted as the session grows)."""

    __tablename__ = "anomaly_scores"
    __table_args__ = (
        UniqueConstraint(
            "session_key", "model_version_id", name="uq_anomaly_scores_session_version"
        ),
        Index(
            "ix_anomaly_scores_flagged",
            "model_version_id",
            "scored_at",
            postgresql_where=text("decision"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session_key: Mapped[str] = mapped_column(String(64), nullable=False)
    model_version_id: Mapped[int] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), nullable=False
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    decision: Mapped[bool] = mapped_column(Boolean, nullable=False)
    n_events: Mapped[int] = mapped_column(Integer, nullable=False)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    scored_at: Mapped[datetime] = _now_column()


class RunbookChunk(Base):
    """One runbook chunk and its embedding (L1). Exact or HNSW cosine search (app/rag/store.py)."""

    __tablename__ = "runbook_chunks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    component: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # fault | distractor
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(String(300), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)  # of text: skip re-embedding
    # 768 = nomic-embed-text's output size (Ollama model page), checked again in app/rag/embed.py
    embedding: Mapped[list[float]] = mapped_column(Vector(768), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    updated_at: Mapped[datetime] = _now_column()


class IncidentMemory(Base):
    """A resolved incident with a USER-CONFIRMED cause (L4, optional past-incident context).

    Only rows with ``confirmed_cause`` are ever retrieved: an unconfirmed model conclusion fed back
    as "memory" would let one wrong answer reinforce itself (docs/RAG.md, L4).
    """

    __tablename__ = "incident_memory"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    summary: Mapped[str] = mapped_column(String(1000), nullable=False)
    confirmed_cause: Mapped[str | None] = mapped_column(String(400), nullable=True)
    embedding: Mapped[list[float]] = mapped_column(Vector(768), nullable=False)
    created_at: Mapped[datetime] = _now_column()


class Incident(Base):
    """One incident: its evidence bundle and everything the four agents produced (M2).

    ``status``: pending -> analysing -> done | fallback. ``llm_status``: ok | unavailable (set by
    FALLBACK). The JSON columns hold the validated Pydantic outputs (app/schemas.py) so a run can
    be inspected and replayed; ``incident_events`` holds every state transition in order.
    """

    __tablename__ = "incidents"
    __table_args__ = (Index("ix_incidents_created", "created_at", "id"),)

    id: Mapped[str] = mapped_column(String(20), primary_key=True)  # inc-<12 hex>
    source: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    llm_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    n_sessions: Mapped[int] = mapped_column(Integer, nullable=False)
    max_score: Mapped[float] = mapped_column(Float, nullable=False)
    category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    severity: Mapped[str | None] = mapped_column(String(20), nullable=True)
    title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    bundle: Mapped[dict] = mapped_column(JSONB, nullable=False)
    scout: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    hypotheses: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    verdicts: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    runbook_ids: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    report_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    fallback_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = _now_column()
    updated_at: Mapped[datetime] = _now_column()


class IncidentEvent(Base):
    """One state transition of the orchestrator for an incident (replayable trace)."""

    __tablename__ = "incident_events"
    __table_args__ = (UniqueConstraint("incident_id", "seq"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_state: Mapped[str] = mapped_column(String(20), nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    at: Mapped[datetime] = _now_column()


class Feedback(Base):
    """A user's judgement of one hypothesis (or, with hypothesis_id "", of the whole incident).

    Unique per (incident, hypothesis, API key): answering again updates the row. Exported for
    evaluation only after the owner's review sets ``reviewed_label`` (docs/FEEDBACK.md)."""

    __tablename__ = "feedback"
    __table_args__ = (
        UniqueConstraint(
            "incident_id", "hypothesis_id", "api_key_id", name="uq_feedback_incident_hyp_key"
        ),
        CheckConstraint("label IN ('correct', 'incorrect', 'unsure')", name="ck_feedback_label"),
        CheckConstraint(
            "reviewed_label IS NULL OR reviewed_label IN ('correct', 'incorrect', 'unsure')",
            name="ck_feedback_reviewed_label",
        ),
        CheckConstraint("hypothesis_id IN ('', 'H1', 'H2', 'H3')", name="ck_feedback_hyp"),
        Index("ix_feedback_reviewed", "reviewed_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    hypothesis_id: Mapped[str] = mapped_column(String(4), nullable=False, server_default="")
    label: Mapped[str] = mapped_column(String(12), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    api_key_id: Mapped[int] = mapped_column(ForeignKey("api_keys.id"), nullable=False)
    reviewed_label: Mapped[str | None] = mapped_column(String(12), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now_column()
    updated_at: Mapped[datetime] = _now_column()


class IncidentSession(Base):
    """A session that live detection put into an incident (migration 0011): at most one each."""

    __tablename__ = "incident_sessions"
    __table_args__ = (Index("ix_incident_sessions_incident", "incident_id"),)

    session_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = _now_column()
