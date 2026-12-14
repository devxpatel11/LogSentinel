"""Similar past incidents (L4, OPTIONAL; off unless enabled).

Resolved incidents whose cause a person confirmed are stored with an embedding of their summary.
For a new incident, the top 2 confirmed incidents at or above ``MEMORY_CUTOFF`` (cosine) are given
to DETECTIVE in a clearly labelled section, each capped at 300 characters. The feature has a flag
(``enabled``) so it can be switched off for the ablation that decides whether it stays
(masterbook L4: keep it only if it measurably helps).

Risk: feeding past conclusions back can repeat a wrong answer. Mitigations: only
``confirmed_cause`` rows (a person checked them), the section says "for reference, may not apply",
and the citation checker still requires every hypothesis to cite lines of the CURRENT bundle.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import IncidentMemory

MEMORY_CUTOFF = 0.6314  # the embedding cut-off chosen on dev retrieval queries (L2)
MAX_PAST = 2
MAX_CHARS = 300


@dataclass(frozen=True)
class PastIncident:
    incident_id: str
    summary: str
    confirmed_cause: str
    similarity: float


def remember(
    db: Session,
    incident_id: str,
    summary: str,
    embedding: Sequence[float],
    confirmed_cause: str | None = None,
) -> None:
    db.add(
        IncidentMemory(
            incident_id=incident_id,
            summary=summary[:1000],
            confirmed_cause=confirmed_cause,
            embedding=list(embedding),
        )
    )


def similar(
    db: Session,
    query_vec: Sequence[float],
    exclude: str | None = None,
    cutoff: float = MEMORY_CUTOFF,
    k: int = MAX_PAST,
) -> list[PastIncident]:
    dist = IncidentMemory.embedding.cosine_distance(list(query_vec))
    stmt = select(IncidentMemory, dist.label("d")).where(
        IncidentMemory.confirmed_cause.is_not(None)
    )
    if exclude:
        stmt = stmt.where(IncidentMemory.incident_id != exclude)
    rows = db.execute(stmt.order_by(dist).limit(k)).all()
    return [
        PastIncident(r[0].incident_id, r[0].summary, r[0].confirmed_cause, round(1 - r.d, 4))
        for r in rows
        if 1 - r.d >= cutoff
    ]


def similar_in_memory(
    items: Sequence[tuple[PastIncident, Sequence[float]]],
    query_vec: Sequence[float],
    exclude: str | None = None,
    cutoff: float = MEMORY_CUTOFF,
    k: int = MAX_PAST,
) -> list[PastIncident]:
    """Same rule without the database (benchmark runs with Docker stopped)."""
    scored = []
    for past, vec in items:
        if past.incident_id == exclude or not past.confirmed_cause:
            continue
        sim = sum(a * b for a, b in zip(vec, query_vec, strict=True))
        if sim >= cutoff:
            scored.append(
                PastIncident(past.incident_id, past.summary, past.confirmed_cause, round(sim, 4))
            )
    return sorted(scored, key=lambda p: (-p.similarity, p.incident_id))[:k]


def past_section(past: Sequence[PastIncident]) -> str:
    from app.llm.scout import neutralise  # summaries may quote log text: same guard as logs

    if not past:
        return ""
    body = "\n".join(
        f"[past-{i}] (user confirmed, similarity {p.similarity:.2f}) "
        f"{neutralise(p.summary)[:MAX_CHARS]} Confirmed cause: "
        f"{neutralise(p.confirmed_cause)[:MAX_CHARS]}"
        for i, p in enumerate(past, 1)
    )
    return (
        "Past incidents (user confirmed; for reference only, they may not apply; cite only "
        f"lines of the current bundle):\n<<<PAST\n{body}\nPAST>>>"
    )
