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
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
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
    created_at: Mapped[datetime] = _now_column()
