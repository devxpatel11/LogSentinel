"""The four-agent orchestrator as an explicit state machine (M2). Plain Python, no framework.

States and the ONLY allowed transitions (any other raises ``IllegalTransition``):

    (start)  -> TRIAGE
    TRIAGE   -> ANALYSE | FALLBACK
    ANALYSE  -> VERIFY  | REPORT  | FALLBACK      REPORT directly: DETECTIVE gave no valid answer
    VERIFY   -> ANALYSE | REPORT  | FALLBACK      ANALYSE again: JUDGE rejected every hypothesis
    REPORT   -> DONE    | FALLBACK
    DONE, FALLBACK: final

Limits (each makes a loop impossible):
* VERIFY -> ANALYSE at most ``detective_retries`` (2) times; after that REPORT with nothing
  verified ("No verified cause. Manual investigation needed.").
* Inside each agent: at most 2 schema/citation retries (SCOUT, DETECTIVE, JUDGE), 1 for SCRIBE.
* One overall deadline per incident (``incident_timeout_s``): checked before every step and passed
  to each model call as its timeout cap; crossing it -> FALLBACK.
* Ollama unreachable / timed out (``LLMUnavailable``), or any unexpected error -> FALLBACK.

FALLBACK writes a deterministic summary (time window, sessions, top templates, max score) and sets
``llm_status="unavailable"``; whatever the agents produced before the failure is kept for
inspection but never presented as a verified cause (verdicts are stored with it).
Every transition goes to the ``Recorder`` (incident_events in Postgres, or a list in memory).

Ablation switches (N3): ``use_rag=False`` gives DETECTIVE no runbooks; ``use_judge=False`` skips
VERIFY (every hypothesis is passed on marked "partial": not verified).

Week 12 gate (docs/GATE_W12.md): ``use_scribe`` defaults to False. SCRIBE was valid in 16/29
end-to-end runs (kill line 90%), so REPORT builds the report by code from the verified facts
(``code_report``); the runtime pipeline is SCOUT -> DETECTIVE -> JUDGE. ``use_scribe=True`` (or
the ``SCRIBE_ENABLED`` setting for the worker) restores the four-role pipeline for experiments.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from app.llm.client import LLMBadRequest, LLMUnavailable, call
from app.llm.detective import DetectiveFailed, run_detective
from app.llm.judge import Aggregate, JudgeStats, aggregate, judge_all
from app.llm.scout import run_scout
from app.llm.scribe import code_report, run_scribe
from app.rag.incident import RetrievedChunk, incident_query
from app.schemas import (
    Category,
    DetectiveOutput,
    EvidenceBundle,
    HypothesisVerdict,
    JudgeOutput,
    Report,
    ScoutOutput,
    Verdict,
)

log = logging.getLogger(__name__)


class State(StrEnum):
    TRIAGE = "TRIAGE"
    ANALYSE = "ANALYSE"
    VERIFY = "VERIFY"
    REPORT = "REPORT"
    DONE = "DONE"
    FALLBACK = "FALLBACK"


TRANSITIONS: dict[State | None, frozenset[State]] = {
    None: frozenset({State.TRIAGE}),
    State.TRIAGE: frozenset({State.ANALYSE, State.FALLBACK}),
    State.ANALYSE: frozenset({State.VERIFY, State.REPORT, State.FALLBACK}),
    State.VERIFY: frozenset({State.ANALYSE, State.REPORT, State.FALLBACK}),
    State.REPORT: frozenset({State.DONE, State.FALLBACK}),
    State.DONE: frozenset(),
    State.FALLBACK: frozenset(),
}
FINAL = {State.DONE, State.FALLBACK}


class IllegalTransition(RuntimeError):
    pass


class IncidentTimeout(Exception):
    pass


class Recorder(Protocol):
    def transition(self, frm: State | None, to: State, detail: dict) -> None: ...


@dataclass
class ListRecorder:
    events: list[tuple[str | None, str, dict]] = field(default_factory=list)

    def transition(self, frm: State | None, to: State, detail: dict) -> None:
        self.events.append((frm.value if frm else None, to.value, detail))


@dataclass
class Limits:
    detective_retries: int = 2
    incident_timeout_s: float = 900.0


@dataclass
class Deps:
    llm: Callable[..., Any] = call
    retrieve: Callable[[str], Sequence[RetrievedChunk]] | None = None  # query -> chunks
    past: Callable[[EvidenceBundle], Sequence[Any]] | None = None  # L4, off when None
    clock: Callable[[], float] = time.monotonic
    use_rag: bool = True
    use_judge: bool = True
    use_scribe: bool = False  # Week 12 gate: SCRIBE below the kill line, report built by code


@dataclass
class Outcome:
    state: State = State.TRIAGE
    llm_status: str = "ok"
    scout: ScoutOutput | None = None
    detective: DetectiveOutput | None = None  # the last valid DETECTIVE answer
    detective_first: DetectiveOutput | None = None  # the first one (ablation: no JUDGE)
    verdicts: JudgeOutput | None = None
    aggregate: Aggregate | None = None
    chunks: list[RetrievedChunk] = field(default_factory=list)
    report: Report | None = None
    fallback_summary: str | None = None
    error: str | None = None
    stats: dict = field(default_factory=dict)
    seconds: float = 0.0


def fallback_summary(bundle: EvidenceBundle, max_score: float, reason: str) -> str:
    tops = "\n".join(f"- {t.template} (count {t.count})" for t in bundle.top_templates[:5])
    return (
        f"## Automatic summary (LLM analysis unavailable)\n"
        f"Window {bundle.window_start.isoformat()} to {bundle.window_end.isoformat()}; "
        f"{bundle.n_sessions} anomalous sessions; highest anomaly score {max_score:.3f}.\n\n"
        f"Most unusual templates:\n{tops}\n\nReason: {reason}. No root cause was verified; "
        f"investigate manually."
    )


class Orchestrator:
    def __init__(
        self,
        deps: Deps | None = None,
        limits: Limits | None = None,
        recorder: Recorder | None = None,
    ) -> None:
        self.deps = deps or Deps()
        self.limits = limits or Limits()
        self.recorder = recorder or ListRecorder()

    # ---- state bookkeeping --------------------------------------------------------------------
    def _go(self, out: Outcome, to: State, **detail: Any) -> None:
        frm = None if out.stats.get("_started") is None else out.state
        if to not in TRANSITIONS[frm]:
            raise IllegalTransition(f"{frm} -> {to}")
        out.stats["_started"] = True
        out.state = to
        self.recorder.transition(frm, to, detail)

    def _remaining(self, deadline: float) -> float:
        left = deadline - self.deps.clock()
        if left <= 0:
            raise IncidentTimeout("per-incident timeout reached")
        return left

    def _kw(self, deadline: float) -> dict:
        return {"overrides": {"timeout_s": max(1.0, self._remaining(deadline))}}

    # ---- the run ------------------------------------------------------------------------------
    def run(self, bundle: EvidenceBundle, max_score: float = 0.0) -> Outcome:
        out = Outcome()
        started = self.deps.clock()
        deadline = started + self.limits.incident_timeout_s
        js = JudgeStats()
        out.stats = {
            "scout": {},
            "detective": [],
            "judge": js.__dict__,
            "scribe": {},
            "detective_rounds": 0,
        }
        try:
            self._go(out, State.TRIAGE)
            out.scout = run_scout(bundle, llm=self.deps.llm, **self._kw(deadline))
            out.stats["scout"] = {"fallback": out.scout.fallback, "attempts": out.scout.attempts}
            self._go(out, State.ANALYSE, category=out.scout.category.value)
            if self.deps.use_rag and self.deps.retrieve is not None:
                try:
                    out.chunks = list(self.deps.retrieve(incident_query(bundle, out.scout)))
                except Exception as exc:  # retrieval down: analyse without runbooks, say so
                    log.warning("retrieval failed", extra={"fields": {"error": type(exc).__name__}})
                    out.stats["retrieval_error"] = type(exc).__name__
            past = list(self.deps.past(bundle)) if self.deps.past else []
            feedback: str | None = None
            while True:
                out.stats["detective_rounds"] += 1
                try:
                    run = run_detective(
                        bundle,
                        out.scout,
                        out.chunks,
                        llm=self.deps.llm,
                        judge_feedback=feedback,
                        past=past,
                        **self._kw(deadline),
                    )
                except DetectiveFailed as exc:
                    out.stats["detective"].append(exc.stats)
                    out.aggregate = Aggregate(kept=[], dropped=[])
                    self._go(out, State.REPORT, reason="detective_failed")
                    break
                out.stats["detective"].append(run.stats)
                out.detective = run.output
                out.detective_first = out.detective_first or run.output
                if not self.deps.use_judge:
                    out.aggregate = Aggregate(
                        kept=[
                            (
                                h,
                                HypothesisVerdict(
                                    hypothesis_id=h.id,
                                    verdict=Verdict.partial,
                                    reason="not verified (JUDGE off)",
                                ),
                            )
                            for h in run.output.hypotheses
                        ],
                        dropped=[],
                    )
                    self._go(out, State.REPORT, reason="judge_disabled")
                    break
                self._go(out, State.VERIFY, hypotheses=len(run.output.hypotheses))
                out.verdicts = judge_all(
                    bundle, run.output, llm=self.deps.llm, stats=js, **self._kw(deadline)
                )
                out.aggregate = aggregate(run.output, out.verdicts)
                verdicts = {v.hypothesis_id: v.verdict.value for v in out.verdicts.verdicts}
                if out.aggregate.all_rejected and out.stats["detective_rounds"] <= (
                    self.limits.detective_retries
                ):
                    feedback = out.aggregate.feedback()
                    self._go(out, State.ANALYSE, reason="all_rejected", verdicts=verdicts)
                    continue
                self._go(out, State.REPORT, verdicts=verdicts)
                break
            if self.deps.use_scribe:
                out.report = run_scribe(
                    bundle,
                    out.scout.category,
                    out.aggregate,
                    out.chunks,
                    max_score,
                    llm=self.deps.llm,
                    **self._kw(deadline),
                ).report
            else:
                out.report = code_report(
                    bundle, out.scout.category, out.aggregate, out.chunks, max_score
                )
            out.stats["scribe"] = {
                "enabled": self.deps.use_scribe,
                "source": out.report.source,
                "attempts": out.report.attempts,
                "violations": len(out.report.fact_check_violations),
            }
            self._go(out, State.DONE, report_source=out.report.source)
        except (LLMUnavailable, LLMBadRequest, IncidentTimeout) as exc:
            self._fallback(out, bundle, max_score, f"{type(exc).__name__}: {str(exc)[:200]}")
        except IllegalTransition:
            raise
        except Exception as exc:  # unrecoverable: never leave the incident without a summary
            log.exception("orchestrator error")
            self._fallback(out, bundle, max_score, f"unexpected {type(exc).__name__}")
        out.seconds = round(self.deps.clock() - started, 2)
        out.stats.pop("_started", None)
        return out

    def _fallback(
        self, out: Outcome, bundle: EvidenceBundle, max_score: float, reason: str
    ) -> None:
        out.error = reason
        out.llm_status = "unavailable"
        out.fallback_summary = fallback_summary(bundle, max_score, reason)
        if out.state not in FINAL:
            self._go(out, State.FALLBACK, reason=reason[:200])


def category_of(out: Outcome) -> Category:
    return out.scout.category if out.scout else Category.unknown
