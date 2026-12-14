"""Deterministic citation checker for DETECTIVE (L3). No model involved.

A hypothesis passes when:
1. it cites at least one log line;
2. every cited line number exists in the evidence bundle and was not withheld (a line that reads
   like a message to an AI model is replaced by a placeholder before any model sees it, so it can
   never be evidence; M3 end-to-end injection test E5);
3. every runbook id it names was actually provided to DETECTIVE for this incident;
4. it is not a duplicate of an earlier hypothesis (same cause after normalising case, spacing and
   punctuation, or the same cited lines with a near-identical cause).

The checker proves that citations EXIST, not that they SUPPORT the claim; meaning is checked by
JUDGE (Week 12), which sees only the cited lines.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import SequenceMatcher

from app.schemas import DetectiveReply

_NORM = re.compile(r"[^a-z0-9]+")


def _norm(text: str) -> str:
    return _NORM.sub(" ", text.lower()).strip()


def check_citations(
    reply: DetectiveReply,
    line_ids: Iterable[int],
    chunk_ids: Iterable[str],
    withheld: Iterable[int] = (),
) -> list[str]:
    """Return human-readable problems (empty list = all citations valid)."""
    lines, chunks, held = set(line_ids), set(chunk_ids), set(withheld)
    problems: list[str] = []
    seen: list[tuple[str, frozenset[int]]] = []
    for n, h in enumerate(reply.hypotheses, start=1):
        if not h.evidence_line_ids:
            problems.append(f"hypothesis {n} cites no log line")
        missing = sorted(set(h.evidence_line_ids) - lines)
        if missing:
            problems.append(
                f"hypothesis {n} cites line(s) {missing} that are not in the bundle "
                f"(valid: 1..{max(lines) if lines else 0})"
            )
        hidden = sorted(set(h.evidence_line_ids) & held)
        if hidden:
            problems.append(
                f"hypothesis {n} cites withheld line(s) {hidden}; withheld lines are not evidence"
            )
        unknown = sorted(set(h.runbook_chunk_ids) - chunks)
        if unknown:
            allowed = ", ".join(sorted(chunks)) or "none"
            problems.append(
                f"hypothesis {n} names runbook id(s) {unknown} that were not provided "
                f"(provided: {allowed})"
            )
        cause, cited = _norm(h.cause), frozenset(h.evidence_line_ids)
        for m, (c2, l2) in enumerate(seen, start=1):
            same_text = cause == c2
            near = cited == l2 and SequenceMatcher(None, cause, c2).ratio() >= 0.9
            if same_text or near:
                problems.append(f"hypothesis {n} duplicates hypothesis {m}")
                break
        seen.append((cause, cited))
    return problems
