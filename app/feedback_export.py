"""Feedback -> evaluation dataset (O2). Policy: docs/FEEDBACK.md.

Only rows the owner REVIEWED (``reviewed_label`` set) are exported; unreviewed opinions never
become data. The export is deterministic (ordered by incident, hypothesis, feedback id; sorted
keys; fixed float formatting via JSON), streams rows with ``yield_per`` so a large table is never
loaded at once, and contains no key material (no api_key_id, no key hash, no name).

One JSON object per line::

    {"incident_id", "source", "category", "hypothesis_id" (null = whole incident),
     "cause", "cited_lines": [{"id", "text"}], "judge_verdict", "label" (reviewed),
     "user_label", "note", "bundle": {...}}
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import IO, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Feedback, Incident

Label = Literal["correct", "incorrect", "unsure"]


class CitedLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    text: str


class ExportRow(BaseModel):
    """The export schema; every line is validated against it before it is written."""

    model_config = ConfigDict(extra="forbid")
    incident_id: str
    source: str
    category: str | None
    hypothesis_id: str | None
    cause: str | None
    cited_lines: list[CitedLine]
    judge_verdict: str | None
    label: Label
    user_label: Label
    note: str | None
    bundle: dict


def rows(db: Session, batch: int = 500) -> Iterator[ExportRow]:
    stmt = (
        select(Feedback, Incident)
        .join(Incident, Incident.id == Feedback.incident_id)
        .where(Feedback.reviewed_label.is_not(None))
        .order_by(Feedback.incident_id, Feedback.hypothesis_id, Feedback.id)
        .execution_options(yield_per=batch)
    )
    for fb, inc in db.execute(stmt):
        hyp = next((h for h in inc.hypotheses or [] if h["id"] == fb.hypothesis_id), None)
        cited = (hyp or {}).get("evidence_line_ids", [])
        verdict = next((v["verdict"] for v in inc.verdicts or []
                        if v["hypothesis_id"] == fb.hypothesis_id), None)  # fmt: skip
        lines = {ln["id"]: ln["text"] for ln in inc.bundle.get("lines", [])}
        yield ExportRow(
            incident_id=inc.id, source=inc.source, category=inc.category,
            hypothesis_id=fb.hypothesis_id or None, cause=hyp["cause"] if hyp else None,
            cited_lines=[CitedLine(id=i, text=lines[i]) for i in cited if i in lines],
            judge_verdict=verdict, label=fb.reviewed_label, user_label=fb.label, note=fb.note,
            bundle=inc.bundle,
        )  # fmt: skip


def export(db: Session, out: IO[str]) -> int:
    n = 0
    for row in rows(db):
        out.write(
            json.dumps(row.model_dump(mode="json"), sort_keys=True, ensure_ascii=False) + "\n"
        )
        n += 1
    return n
