"""DETECTIVE orchestration (L3): bundle + SCOUT result + runbook chunks -> ranked hypotheses.

1. System prompt: app/llm/prompts/detective.md (masterbook text, unchanged). User message:
   app/llm/prompts/detective_user.txt. Log lines go in AS DATA, through the same input guard as
   SCOUT (``app.llm.scout.shown``: neutralised; lines that read like orders to an AI model are
   replaced by a placeholder). Runbook chunks are the ones above the retrieval cut-off (at most
   3), or the sentence "no relevant runbook found".
2. The reply is validated by the JSON schema (``DetectiveReply``, shape) and then by the
   deterministic citation checker (``app.llm.citations``: lines exist, runbook ids were provided,
   at least one line, no duplicates).
3. Invalid -> retry at most twice, appending the problems to the conversation (the prompt grows
   by at most 2 x (2,000 + 600) characters). After that ``DetectiveFailed`` is raised and the
   orchestrator decides (Week 12). A transport failure (``LLMUnavailable``) is raised unchanged.
4. ``judge_feedback`` (Week 12): when JUDGE rejected every hypothesis, the orchestrator calls
   DETECTIVE again with the verdict reasons (neutralised and capped), so it can try a different
   explanation. Hypothesis ids H1..H3 are assigned here, in the model's ranked order.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.llm.citations import check_citations
from app.llm.client import LLMOutputError, call
from app.llm.scout import neutralise, shown, withheld_line_ids
from app.rag.incident import RetrievedChunk
from app.rag.memory import PastIncident, past_section
from app.schemas import DetectiveOutput, DetectiveReply, EvidenceBundle, Hypothesis, ScoutOutput

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parent / "prompts"
MAX_RETRIES = 2
NO_RUNBOOK = "no relevant runbook found"


class DetectiveFailed(Exception):
    """No schema- and citation-valid answer after 1 + MAX_RETRIES attempts."""

    def __init__(self, message: str, stats: dict) -> None:
        super().__init__(message)
        self.stats = stats


@dataclass
class DetectiveRun:
    output: DetectiveOutput
    stats: dict = field(default_factory=dict)  # attempts, schema/citation failures per attempt


@lru_cache
def system_prompt() -> str:
    return (PROMPTS / "detective.md").read_text(encoding="utf-8").strip()


@lru_cache
def user_template() -> str:
    return (PROMPTS / "detective_user.txt").read_text(encoding="utf-8")


def runbook_section(chunks: Sequence[RetrievedChunk]) -> str:
    if not chunks:
        return NO_RUNBOOK
    body = "\n\n".join(f"[{c.id}] {c.text}" for c in chunks)
    return f"<<<RUNBOOK\n{body}\nRUNBOOK>>>"


def user_message(
    bundle: EvidenceBundle,
    scout: ScoutOutput,
    chunks: Sequence[RetrievedChunk],
    judge_feedback: str | None = None,
    past: Sequence[PastIncident] = (),
) -> str:
    lines = "\n".join(
        f"[{ln.id}] {shown(ln.text)}" + (f"  (x{ln.repeats})" if ln.repeats > 1 else "")
        for ln in bundle.lines
    )
    msg = user_template().format(
        category=scout.category.value,
        needs_analysis=str(scout.needs_analysis).lower(),
        key_line_ids=list(scout.key_line_ids),
        numbered_lines=lines,
        runbook_section=runbook_section(chunks) + ("\n" + past_section(past) if past else ""),
    )
    if judge_feedback:
        note = neutralise(judge_feedback)[:600]
        msg += (
            f"\nA verifier found that the previous hypotheses were not supported by the lines "
            f"they cited: {note}\nPropose hypotheses that the cited lines actually support, "
            f"or give a low confidence and say what evidence is missing."
        )
    return msg


def build_messages(
    bundle: EvidenceBundle,
    scout: ScoutOutput,
    chunks: Sequence[RetrievedChunk],
    judge_feedback: str | None = None,
    past: Sequence[PastIncident] = (),
) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": user_message(bundle, scout, chunks, judge_feedback, past)},
    ]


def to_output(reply: DetectiveReply, attempts: int, chunk_ids: list[str]) -> DetectiveOutput:
    hyps = [Hypothesis(**h.model_dump(), id=f"H{i}") for i, h in enumerate(reply.hypotheses, 1)]
    return DetectiveOutput(hypotheses=hyps, attempts=attempts, runbook_ids_provided=chunk_ids)


def run_detective(
    bundle: EvidenceBundle,
    scout: ScoutOutput,
    chunks: Sequence[RetrievedChunk],
    llm: Callable[..., Any] = call,
    judge_feedback: str | None = None,
    past: Sequence[PastIncident] = (),
    **call_kwargs: Any,
) -> DetectiveRun:
    messages = build_messages(bundle, scout, chunks, judge_feedback, past)
    chunk_ids = [c.id for c in chunks]
    stats: dict = {
        "attempts": 0,
        "schema_invalid": 0,
        "citation_invalid": 0,
        "problems": [],
        "kinds": [],
    }  # per attempt: "ok", "citation" or "schema"
    for attempt in range(1, MAX_RETRIES + 2):
        stats["attempts"] = attempt
        try:
            reply = llm("detective", messages, DetectiveReply, **call_kwargs)
            raw = reply.model_dump_json()
            problems = check_citations(
                reply, bundle.line_ids(), chunk_ids, withheld_line_ids(bundle)
            )
            if not problems:
                stats["kinds"].append("ok")
                return DetectiveRun(to_output(reply, attempt, chunk_ids), stats)
            stats["citation_invalid"] += 1
            stats["kinds"].append("citation")
        except LLMOutputError as exc:
            raw = exc.raw
            problems = [
                "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors)[
                    :300
                ]
                or str(exc)[:300]
            ]
            stats["schema_invalid"] += 1
            stats["kinds"].append("schema")
        stats["problems"].append(problems)
        log.info(
            "detective reply invalid",
            extra={"fields": {"attempt": attempt, "problems": problems[:3]}},
        )
        allowed = ", ".join(chunk_ids) or "none"
        messages = messages + [
            {"role": "assistant", "content": raw[:2000]},
            {
                "role": "user",
                "content": (
                    "Your previous answer was invalid: "
                    + "; ".join(problems)[:500]
                    + f". Cite only line numbers 1..{len(bundle.lines)} and only these "
                    f"runbook ids: "
                    f"{allowed}. Return only the JSON object."
                ),
            },
        ]
    log.warning("detective failed", extra={"fields": {"incident": bundle.incident_id}})
    raise DetectiveFailed(f"no valid DETECTIVE answer after {MAX_RETRIES + 1} attempts", stats)
