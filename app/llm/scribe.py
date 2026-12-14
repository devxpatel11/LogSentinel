"""SCRIBE orchestration (M1): verified hypotheses -> short Markdown report, checked by code.

* Input = incident metadata, the hypotheses JUDGE kept (supported, or partial marked "partially
  supported") with their cited lines, and runbook text (the chunks the kept hypotheses used; if
  none, every chunk DETECTIVE was given). Log lines go in through the same guard as elsewhere.
* Checks after every answer (``report_problems``): the deterministic fact checker
  (app/llm/factcheck.py: numbers, timestamps, quoted tokens must appear in the input), the five
  required sections, the 250-word limit, and the "No verified cause" sentence when nothing was
  kept. Any problem -> ONE retry with the problems listed. Still failing -> the report is built by
  code from the same facts (``deterministic_report``) and marked ``source="deterministic"``.
* Title and severity are set by code, never by the model (``ticket_fields``): severity comes from a
  fixed rule on the anomaly score and the number of affected sessions.
* Week 12 gate (docs/GATE_W12.md): SCRIBE was valid in 16/29 end-to-end runs, below the 90% kill
  line, so the runtime pipeline no longer calls it by default: ``code_report`` builds the report
  from the same facts (Deps.use_scribe / settings.scribe_enabled switch it back on).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.llm.client import call
from app.llm.factcheck import check_report
from app.llm.judge import Aggregate
from app.llm.scout import shown
from app.rag.incident import RetrievedChunk
from app.schemas import Category, EvidenceBundle, Report, Severity, Verdict

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parent / "prompts"
MAX_RETRIES = 1
MAX_WORDS = 250
SECTIONS = ("Summary", "Most likely cause", "Evidence", "Suggested next steps", "Uncertainty")
NO_CAUSE = "No verified cause. Manual investigation needed."
NO_RUNBOOK = "No runbook guidance available"


@lru_cache
def system_prompt() -> str:
    return (PROMPTS / "scribe.md").read_text(encoding="utf-8").strip()


@lru_cache
def user_template() -> str:
    return (PROMPTS / "scribe_user.txt").read_text(encoding="utf-8")


def severity(max_score: float, n_sessions: int) -> Severity:
    """Fixed rule (never the model): score = the detector's anomaly score scaled to 0..1."""
    if max_score >= 0.9 and n_sessions >= 10:
        return Severity.critical
    if max_score >= 0.9:
        return Severity.high
    if max_score >= 0.7:
        return Severity.medium
    return Severity.low


def ticket_title(category: Category, agg: Aggregate) -> str:
    label = category.value.replace("_", " ")
    if agg.kept:
        h, v = agg.kept[0]
        tag = "" if v.verdict == Verdict.supported else " (partially supported)"
        return f"{label.capitalize()}: {h.cause[:110]}{tag}"[:160]
    return f"{label.capitalize()}: anomaly without a verified cause"


def _kept_lines(bundle: EvidenceBundle, agg: Aggregate) -> list[int]:
    return sorted({i for h, _ in agg.kept for i in h.evidence_line_ids})


def scribe_input(
    bundle: EvidenceBundle, category: Category, agg: Aggregate, chunks: Sequence[RetrievedChunk]
) -> str:
    if agg.kept:
        hyps = "\n".join(
            f"- {h.id} ({'supported' if v.verdict == Verdict.supported else 'partially supported'})"
            f": {h.cause}; cited lines {sorted(h.evidence_line_ids)}"
            for h, v in agg.kept
        )
    else:
        hyps = "(none: no hypothesis was verified)"
    by_id = {ln.id: ln for ln in bundle.lines}
    lines = "\n".join(f"[{i}] {shown(by_id[i].text)}" for i in _kept_lines(bundle, agg))
    used = {c for h, _ in agg.kept for c in h.runbook_chunk_ids}
    rb = [c for c in chunks if c.id in used] or list(chunks)
    runbook = "\n\n".join(f"[{c.id}] {c.text}" for c in rb) or "(none)"
    return user_template().format(
        incident_id=bundle.incident_id,
        start=bundle.window_start.isoformat(),
        end=bundle.window_end.isoformat(),
        n_sessions=bundle.n_sessions,
        category=category.value,
        verified_hypotheses=hyps,
        cited_lines=lines or "(none)",
        runbook_text=runbook,
    )


def _has_section(md: str, name: str) -> bool:
    return bool(re.search(rf"(?im)^\s*(#+\s*|\*\*)\s*(\d+[.)]\s*)?{re.escape(name)}\b", md))


def report_problems(md: str, source: str, agg: Aggregate) -> list[str]:
    problems = check_report(md, source)
    missing = [s for s in SECTIONS if not _has_section(md, s)]
    if missing:
        problems.append(f"missing sections: {', '.join(missing)}")
    words = len(md.split())
    if words > MAX_WORDS:
        problems.append(f"{words} words (limit {MAX_WORDS})")
    if not agg.kept and NO_CAUSE.lower() not in md.lower():
        problems.append(f'no verified hypothesis: write "{NO_CAUSE}" under Most likely cause')
    return problems


FAILED_NOTE = (
    "The report text was not written by SCRIBE because its draft failed the fact check or the "
    "model was unavailable."
)
OFF_NOTE = (
    "This report was built by code from the verified facts; the SCRIBE model is switched off "
    "(it failed the Week 12 reliability gate)."
)


def deterministic_report(
    bundle: EvidenceBundle,
    category: Category,
    agg: Aggregate,
    chunks: Sequence[RetrievedChunk],
    note: str = FAILED_NOTE,
) -> str:
    """Built by code from the same facts SCRIBE got; used when SCRIBE's report fails its checks."""
    if agg.kept:
        cause = "\n".join(
            f"- {h.cause}" + ("" if v.verdict == Verdict.supported else " (partially supported)")
            for h, v in agg.kept
        )
        evidence = "\n".join(f"- {h.id}: lines {sorted(h.evidence_line_ids)}" for h, _ in agg.kept)
    else:
        cause, evidence = NO_CAUSE, "- No line was confirmed as evidence for a cause."
    used = {c for h, _ in agg.kept for c in h.runbook_chunk_ids}
    steps = [c for c in chunks if c.id in used] or list(chunks)
    nxt = "\n".join(f"- See runbook {c.id}: {c.title}" for c in steps) or f"- {NO_RUNBOOK}."
    return (
        f"## Summary\nAnomalous log activity in category {category.value} between "
        f"{bundle.window_start.isoformat()} and {bundle.window_end.isoformat()} "
        f"({bundle.n_sessions} sessions). This report was generated without a language model.\n\n"
        f"## Most likely cause\n{cause}\n\n## Evidence\n{evidence}\n\n"
        f"## Suggested next steps\n{nxt}\n\n## Uncertainty\n"
        + (
            ""
            if agg.kept and all(v.verdict == Verdict.supported for _, v in agg.kept)
            else "Some or all of the cause is not fully supported by the cited lines. "
        )
        + note
    )


def _fields(bundle: EvidenceBundle, category: Category, agg: Aggregate, max_score: float) -> dict:
    return {
        "incident_id": bundle.incident_id,
        "title": ticket_title(category, agg),
        "category": category,
        "severity": severity(max_score, bundle.n_sessions),
        "verified_cause": bool(agg.kept),
    }


def code_report(
    bundle: EvidenceBundle,
    category: Category,
    agg: Aggregate,
    chunks: Sequence[RetrievedChunk],
    max_score: float,
) -> Report:
    """The runtime report while SCRIBE is off: no model call, nothing to fact-check."""
    md = deterministic_report(bundle, category, agg, chunks, note=OFF_NOTE)
    fields = _fields(bundle, category, agg, max_score)
    return Report(**fields, markdown=md, source="deterministic", attempts=0)


@dataclass
class ScribeRun:
    report: Report
    stats: dict = field(default_factory=dict)


def run_scribe(
    bundle: EvidenceBundle,
    category: Category,
    agg: Aggregate,
    chunks: Sequence[RetrievedChunk],
    max_score: float,
    llm: Callable[..., Any] = call,
    **call_kwargs: Any,
) -> ScribeRun:
    source = scribe_input(bundle, category, agg, chunks)
    messages = [{"role": "system", "content": system_prompt()}, {"role": "user", "content": source}]
    stats: dict = {"attempts": 0, "problems": []}
    md, problems = "", []
    for attempt in range(1, MAX_RETRIES + 2):
        stats["attempts"] = attempt
        md = str(llm("scribe", messages, None, **call_kwargs)).strip()
        problems = report_problems(md, source, agg)
        stats["problems"].append(problems)
        if not problems:
            break
        messages = messages + [
            {"role": "assistant", "content": md[:3000]},
            {
                "role": "user",
                "content": "Your report breaks the rules: "
                + "; ".join(problems)[:600]
                + ". Rewrite it using only facts from the input. Return the Markdown report only.",
            },
        ]
    fields = _fields(bundle, category, agg, max_score)
    if problems:
        log.warning(
            "scribe report replaced",
            extra={"fields": {"incident": bundle.incident_id, "problems": problems[:3]}},
        )
        rep = Report(
            **fields,
            markdown=deterministic_report(bundle, category, agg, chunks),
            source="deterministic",
            fact_check_violations=problems[:50],
            attempts=stats["attempts"],
        )
    else:
        rep = Report(**fields, markdown=md, source="scribe", attempts=stats["attempts"])
    return ScribeRun(rep, stats)
