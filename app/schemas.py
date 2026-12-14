"""Contracts between the components (K0): every message is validated where it is received.

Pipeline:  anomaly_scores --(K1 builder)--> EvidenceBundle --SCOUT--> ScoutOutput
           --DETECTIVE--> DetectiveOutput (Hypothesis x 1..3) --JUDGE--> JudgeOutput
           --SCRIBE--> Report (Markdown + code-built ticket fields)

Rules that hold for every model here:
* ``extra="forbid"``: an unknown field is an error (an LLM adding "explanation" is caught).
* Closed vocabularies are enums (``Category``, ``Verdict``), never free text.
* Lists have maximum lengths; strings have maximum lengths (bounded prompt and DB sizes).
* Citations are checked against the bundle: pass ``context={"line_ids": {...}}`` (and, for the
  judge, ``"hypothesis_ids"``) to ``model_validate``/``model_validate_json``. A model that cites
  a line the bundle does not contain is rejected, which is how a hallucinated citation shows up.
The LLM-facing schemas (``ScoutReply`` etc.) contain only what the model must produce; fields the
system sets (``fallback``) live in the subclass the orchestrator returns.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

MAX_BUNDLE_LINES = 40
LineId = Annotated[int, Field(ge=1, le=MAX_BUNDLE_LINES)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]


class Category(StrEnum):
    """Closed incident taxonomy (docs/TAXONOMY.md)."""

    resource_exhaustion = "resource_exhaustion"
    network = "network"
    storage = "storage"
    application_error = "application_error"
    configuration = "configuration"
    dependency_failure = "dependency_failure"
    security_suspected = "security_suspected"
    unknown = "unknown"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _check_cited(ids: list[int], info: ValidationInfo, what: str) -> list[int]:
    if len(set(ids)) != len(ids):
        raise ValueError(f"{what}: duplicate line ids")
    known = (info.context or {}).get("line_ids")
    if known is not None:
        missing = sorted(set(ids) - set(known))
        if missing:
            raise ValueError(f"{what}: line ids {missing} are not in the evidence bundle")
    return ids


# ---- evidence bundle (deterministic, built by app/incidents/bundle.py) -------------------------
class TemplateStat(Strict):
    template: str = Field(min_length=1, max_length=300)
    count: int = Field(ge=1)
    score: float = Field(ge=0.0)  # rarity x anomaly weight (K1); higher = more suspicious


class EvidenceLine(Strict):
    id: LineId
    text: str = Field(min_length=1, max_length=600)  # already redacted
    session_id: str | None = Field(default=None, max_length=100)
    repeats: int = Field(default=1, ge=1)  # identical template collapsed into one line


class EvidenceBundle(Strict):
    incident_id: str = Field(pattern=r"^inc-[0-9a-f]{12}$")
    window_start: datetime
    window_end: datetime
    n_sessions: int = Field(ge=1)
    session_ids: list[str] = Field(min_length=1, max_length=50)
    top_templates: list[TemplateStat] = Field(min_length=1, max_length=10)
    lines: list[EvidenceLine] = Field(min_length=1, max_length=MAX_BUNDLE_LINES)
    token_count: int = Field(ge=1)

    @model_validator(mode="after")
    def _consistent(self) -> EvidenceBundle:
        if self.window_end < self.window_start:
            raise ValueError("window_end is before window_start")
        ids = [ln.id for ln in self.lines]
        if ids != list(range(1, len(ids) + 1)):
            raise ValueError("line ids must be 1..n, unique and contiguous")
        return self

    def line_ids(self) -> set[int]:
        return {ln.id for ln in self.lines}


# ---- SCOUT -------------------------------------------------------------------------------------
class ScoutReply(Strict):
    """What the SCOUT model must return (and the JSON schema it is given)."""

    category: Category
    needs_analysis: bool
    key_line_ids: list[LineId] = Field(default_factory=list, max_length=5)

    @field_validator("key_line_ids")
    @classmethod
    def _cited(cls, v: list[int], info: ValidationInfo) -> list[int]:
        return _check_cited(v, info, "key_line_ids")


class ScoutOutput(ScoutReply):
    """What the orchestrator returns: the reply plus how it was obtained."""

    fallback: bool = False  # True = the model failed validation 3 times; defaults applied
    attempts: int = Field(default=1, ge=1, le=3)
    # K4 input-path guard (app/llm/scout.py): lines shown to the model as a placeholder because
    # they read like instructions to an AI, and a deterministic override of the model's answer.
    withheld_line_ids: list[LineId] = Field(default_factory=list, max_length=40)
    override: Literal["security_without_evidence"] | None = None


# ---- DETECTIVE ---------------------------------------------------------------------------------
# Week 11 (L3): the LLM-facing reply follows the masterbook DETECTIVE prompt exactly (cause, cited
# lines, runbook ids, confidence); hypothesis ids H1..H3 are assigned by code in ranked order, and
# the category comes from SCOUT, so the model is not asked for either.
class HypothesisReply(Strict):
    cause: str = Field(min_length=10, max_length=400)
    evidence_line_ids: list[LineId] = Field(min_length=1, max_length=5)
    runbook_chunk_ids: list[str] = Field(default_factory=list, max_length=3)
    confidence: Confidence

    @field_validator("evidence_line_ids")
    @classmethod
    def _cited(cls, v: list[int], info: ValidationInfo) -> list[int]:
        return _check_cited(v, info, "evidence_line_ids")

    @field_validator("runbook_chunk_ids")
    @classmethod
    def _chunks(cls, v: list[str], info: ValidationInfo) -> list[str]:
        known = (info.context or {}).get("chunk_ids")
        if known is not None and set(v) - set(known):
            raise ValueError(f"runbook_chunk_ids {sorted(set(v) - set(known))} were not retrieved")
        return v


class DetectiveReply(Strict):
    """What the DETECTIVE model must return (and the JSON schema it is given)."""

    hypotheses: list[HypothesisReply] = Field(min_length=1, max_length=3)


class Hypothesis(HypothesisReply):
    id: str = Field(pattern=r"^H[1-3]$")  # rank order assigned by code: H1 = most likely


class DetectiveOutput(Strict):
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=3)
    attempts: int = Field(default=1, ge=1, le=3)
    runbook_ids_provided: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def _unique(self) -> DetectiveOutput:
        ids = [h.id for h in self.hypotheses]
        if len(set(ids)) != len(ids):
            raise ValueError("hypothesis ids must be unique")
        return self


# ---- JUDGE -------------------------------------------------------------------------------------
# Week 12 (M0): one call per hypothesis; JUDGE sees only the claim and the raw lines it cites.
class Verdict(StrEnum):
    supported = "supported"  # the lines directly show or strongly imply the claim
    partial = "partial"  # only part of the claim, or weakly
    unsupported = "unsupported"  # unrelated, contradicting, or not shown by the lines


class JudgeReply(Strict):
    """What the JUDGE model must return for ONE claim."""

    verdict: Verdict
    reason: str = Field(min_length=3, max_length=300)  # prompt asks for at most 25 words


class HypothesisVerdict(Strict):
    hypothesis_id: str = Field(pattern=r"^H[1-3]$")
    verdict: Verdict
    reason: str = Field(min_length=3, max_length=300)
    fallback: bool = False  # True = JUDGE gave no valid answer; treated as unsupported


class JudgeOutput(Strict):
    verdicts: list[HypothesisVerdict] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def _known(self, info: ValidationInfo) -> JudgeOutput:
        ids = [v.hypothesis_id for v in self.verdicts]
        if len(set(ids)) != len(ids):
            raise ValueError("one verdict per hypothesis")
        known = (info.context or {}).get("hypothesis_ids")
        if known is not None and set(ids) - set(known):
            raise ValueError(f"verdicts for unknown hypotheses {sorted(set(ids) - set(known))}")
        return self


# ---- SCRIBE ------------------------------------------------------------------------------------
# Week 12 (M1): SCRIBE writes Markdown only; ticket fields (title, severity) are set by code and
# severity comes from a deterministic rule on the anomaly score, never from a model.
class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class Report(Strict):
    incident_id: str = Field(pattern=r"^inc-[0-9a-f]{12}$")
    title: str = Field(min_length=5, max_length=160)
    category: Category
    severity: Severity
    markdown: str = Field(min_length=20, max_length=6000)
    verified_cause: bool  # at least one hypothesis judged supported or partial
    source: Literal["scribe", "deterministic"]  # deterministic = SCRIBE off or failed its checks
    fact_check_violations: list[str] = Field(default_factory=list, max_length=50)
    attempts: int = Field(default=1, ge=0, le=2)
