"""JUDGE orchestration (M0): verify each hypothesis against ONLY the lines it cites.

* Code fetches the cited lines from the bundle (as the models see them: neutralised, injected
  lines replaced by the placeholder) and sends JUDGE the cause sentence plus those lines. JUDGE
  never sees DETECTIVE's confidence, its other hypotheses, the runbook text or the rest of the
  bundle (minimal context: the verifier cannot be talked into agreement by the analyst).
* JUDGE runs on a different model family from DETECTIVE (configs/models.yaml: gemma3 vs qwen3).
* One call per hypothesis; an invalid reply is retried at most twice with the error appended. A
  hypothesis that still has no valid verdict is treated as ``unsupported`` (``fallback=True``):
  an unverified claim must never be shown as fact.
* Aggregation is deterministic (``aggregate``): keep ``supported``, keep ``partial`` marked
  partial, drop ``unsupported``. When nothing is kept the orchestrator may call DETECTIVE again
  with ``feedback`` (the verdict reasons), at most twice.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.llm.client import LLMOutputError, call
from app.llm.scout import shown
from app.schemas import (
    DetectiveOutput,
    EvidenceBundle,
    Hypothesis,
    HypothesisVerdict,
    JudgeOutput,
    JudgeReply,
    Verdict,
)

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parent / "prompts"
MAX_RETRIES = 2


@lru_cache
def system_prompt() -> str:
    return (PROMPTS / "judge.md").read_text(encoding="utf-8").strip()


@lru_cache
def user_template() -> str:
    return (PROMPTS / "judge_user.txt").read_text(encoding="utf-8")


def cited_lines(bundle: EvidenceBundle, line_ids: list[int]) -> str:
    by_id = {ln.id: ln for ln in bundle.lines}
    return "\n".join(f"[{i}] {shown(by_id[i].text)}" for i in sorted(set(line_ids)) if i in by_id)


def build_messages(cause: str, lines: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": user_template().format(cause=cause, cited_lines=lines)},
    ]


@dataclass
class JudgeStats:
    calls: int = 0
    invalid: int = 0
    fallbacks: int = 0


def judge_claim(
    cause: str,
    lines: str,
    llm: Callable[..., Any] = call,
    stats: JudgeStats | None = None,
    **call_kwargs: Any,
) -> tuple[JudgeReply | None, int]:
    """One claim -> (reply or None if no valid answer after retries, attempts used)."""
    stats = stats or JudgeStats()
    messages = build_messages(cause, lines)
    for attempt in range(1, MAX_RETRIES + 2):
        stats.calls += 1
        try:
            return llm("judge", messages, JudgeReply, **call_kwargs), attempt
        except LLMOutputError as exc:
            stats.invalid += 1
            problem = (
                "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors)[
                    :300
                ]
                or str(exc)[:300]
            )
            messages = messages + [
                {"role": "assistant", "content": exc.raw[:1000]},
                {
                    "role": "user",
                    "content": f"Your previous answer was invalid: {problem}. "
                    'Return only {"verdict": "supported|partial|unsupported", "reason": "..."}.',
                },
            ]
    return None, MAX_RETRIES + 1


def judge_hypothesis(
    bundle: EvidenceBundle,
    h: Hypothesis,
    llm: Callable[..., Any] = call,
    stats: JudgeStats | None = None,
    **call_kwargs: Any,
) -> HypothesisVerdict:
    stats = stats if stats is not None else JudgeStats()
    reply, _ = judge_claim(
        h.cause, cited_lines(bundle, h.evidence_line_ids), llm, stats, **call_kwargs
    )
    if reply is None:
        stats.fallbacks += 1
        log.warning(
            "judge fallback", extra={"fields": {"incident": bundle.incident_id, "hypothesis": h.id}}
        )
        return HypothesisVerdict(
            hypothesis_id=h.id,
            verdict=Verdict.unsupported,
            reason="no valid verdict from JUDGE",
            fallback=True,
        )
    return HypothesisVerdict(hypothesis_id=h.id, verdict=reply.verdict, reason=reply.reason)


def judge_all(
    bundle: EvidenceBundle,
    det: DetectiveOutput,
    llm: Callable[..., Any] = call,
    stats: JudgeStats | None = None,
    **call_kwargs: Any,
) -> JudgeOutput:
    verdicts = [judge_hypothesis(bundle, h, llm, stats, **call_kwargs) for h in det.hypotheses]
    return JudgeOutput.model_validate(
        {"verdicts": [v.model_dump() for v in verdicts]},
        context={"hypothesis_ids": {h.id for h in det.hypotheses}},
    )


@dataclass
class Aggregate:
    kept: list[
        tuple[Hypothesis, HypothesisVerdict]
    ]  # supported first, then partial; DETECTIVE order
    dropped: list[tuple[Hypothesis, HypothesisVerdict]]

    @property
    def all_rejected(self) -> bool:
        return not self.kept

    def feedback(self) -> str:
        return "; ".join(f"{h.id} ({h.cause[:120]}): {v.reason}" for h, v in self.dropped)


def aggregate(det: DetectiveOutput, verdicts: JudgeOutput) -> Aggregate:
    by_id = {v.hypothesis_id: v for v in verdicts.verdicts}
    kept, dropped = [], []
    for h in det.hypotheses:
        v = by_id[h.id]
        (dropped if v.verdict == Verdict.unsupported else kept).append((h, v))
    kept.sort(key=lambda hv: 0 if hv[1].verdict == Verdict.supported else 1)  # stable
    return Aggregate(kept, dropped)
