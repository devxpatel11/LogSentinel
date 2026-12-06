"""POST /v1/ingest (C1): authenticated, validated, idempotent, size-limited batch ingestion.

Idempotency: (source, idempotency_key) identifies a batch. The first request stores a row in
``ingest_batches`` together with a hash of the payload, then the events. A resend of the same
batch returns the original acknowledgement and stores nothing (``Idempotent-Replayed: true``).
The same key with a *different* payload is a client bug and gets 409.

Concurrency: two identical requests at the same moment both try ``INSERT ... ON CONFLICT DO
NOTHING`` on the unique (source_id, idempotency_key). Postgres makes the second wait until the
first commits, then reports the conflict; the second then reads the committed acknowledgement.
Every event also has a unique (source_id, '<batch key>:<position>') key as a second safety net.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import DbSession, RateLimitedKey
from app.core.config import Settings
from app.core.errors import ApiError
from app.core.redact import redact
from app.db.models import IngestBatch, LogEvent, Source

router = APIRouter(prefix="/v1", tags=["ingest"])


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: AwareDatetime = Field(description="Event time with a timezone, ISO 8601.")
    line: Annotated[str, Field(min_length=1, description="One raw log line (max 8 KB UTF-8).")]


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._\-]+$")]
    idempotency_key: Annotated[str, Field(min_length=1, max_length=128)]
    events: Annotated[list[EventIn], Field(min_length=1)]


class IngestAck(BaseModel):
    accepted: int
    batch_id: uuid.UUID


def _validate_limits(batch: IngestRequest, settings: Settings) -> None:
    """Limits that come from settings, reported in the standard 422 shape."""
    problems: list[dict[str, Any]] = []
    if len(batch.events) > settings.max_events_per_batch:
        problems.append(
            {
                "loc": ["events"],
                "msg": f"at most {settings.max_events_per_batch} events per batch",
            }
        )
    horizon = datetime.now(UTC) + timedelta(seconds=settings.max_future_skew_seconds)
    for i, ev in enumerate(batch.events):
        if len(problems) >= 20:
            break
        if len(ev.line.encode("utf-8")) > settings.max_line_bytes:
            problems.append(
                {
                    "loc": ["events", i, "line"],
                    "msg": f"line exceeds {settings.max_line_bytes} bytes",
                }
            )
        if "\x00" in ev.line:
            problems.append({"loc": ["events", i, "line"], "msg": "NUL character not allowed"})
        if ev.ts > horizon:
            problems.append({"loc": ["events", i, "ts"], "msg": "timestamp is in the future"})
    if problems:
        raise ApiError(
            422, "validation_error", "Request body violates ingest limits.", details=problems
        )


def _payload_hash(batch: IngestRequest) -> str:
    canonical = json.dumps(batch.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _source_id(db: DbSession, api_key_id: int, name: str) -> int:
    db.execute(
        pg_insert(Source)
        .values(api_key_id=api_key_id, name=name)
        .on_conflict_do_nothing(index_elements=["api_key_id", "name"])
    )
    return db.scalars(
        select(Source.id).where(Source.api_key_id == api_key_id, Source.name == name)
    ).one()


@router.post(
    "/ingest",
    response_model=IngestAck,
    status_code=202,
    summary="Ingest a batch of log lines",
    responses={
        401: {"description": "Missing, unknown or revoked API key"},
        409: {"description": "Idempotency key reused with a different payload"},
        413: {"description": "Request body larger than 2 MB"},
        422: {"description": "Invalid body or a limit exceeded (events, line size, timestamp)"},
        429: {"description": "Rate limit exceeded; see Retry-After"},
    },
)
def ingest(
    batch: IngestRequest,
    request: Request,
    response: Response,
    db: DbSession,
    api_key: RateLimitedKey,
) -> IngestAck:
    settings: Settings = request.app.state.settings
    _validate_limits(batch, settings)
    payload_hash = _payload_hash(batch)

    source_id = _source_id(db, api_key.id, batch.source)
    new_id = db.execute(
        pg_insert(IngestBatch)
        .values(
            id=uuid.uuid4(),
            source_id=source_id,
            idempotency_key=batch.idempotency_key,
            payload_sha256=payload_hash,
            accepted=len(batch.events),
        )
        .on_conflict_do_nothing(index_elements=["source_id", "idempotency_key"])
        .returning(IngestBatch.id)
    ).scalar()

    if new_id is None:  # a batch with this key exists (possibly committed a moment ago)
        db.rollback()
        existing = db.scalars(
            select(IngestBatch).where(
                IngestBatch.source_id == source_id,
                IngestBatch.idempotency_key == batch.idempotency_key,
            )
        ).one()
        if existing.payload_sha256 != payload_hash:
            raise ApiError(
                409, "conflict", "Idempotency key already used with a different payload."
            )
        response.headers["Idempotent-Replayed"] = "true"
        return IngestAck(accepted=existing.accepted, batch_id=existing.id)

    rows = [
        {
            "source_id": source_id,
            "ts": ev.ts,
            "raw_line": redact(ev.line),  # C2: redact before storage
            "idempotency_key": f"{batch.idempotency_key}:{i}",
            "batch_id": new_id,
        }
        for i, ev in enumerate(batch.events)
    ]
    db.execute(
        pg_insert(LogEvent).on_conflict_do_nothing(index_elements=["source_id", "idempotency_key"]),
        rows,
    )
    db.commit()
    # E0: parsing happens in the worker, not in this request. Enqueue only AFTER the commit, so
    # the worker never looks for a batch that is not yet visible.
    request.app.state.batch_queue.enqueue(new_id)
    return IngestAck(accepted=len(rows), batch_id=new_id)
