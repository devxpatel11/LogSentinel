"""SCOUT orchestration (K2): bundle -> prompt -> model -> validated ScoutOutput.

1. The system prompt is app/llm/prompts/scout.md: the masterbook text plus one-line category
   definitions added in K4 prompt iteration v2 (docs/SCOUT.md; all versions are kept in
   reports/scout/prompt_versions/). Few-shot examples
   are app/llm/prompts/scout_examples/*.json (built from DEV bundles only, never held-out).
2. The bundle goes into the user template between <<<LOGS and LOGS>>> AS DATA. Every piece of
   log-derived text is first neutralised (``neutralise``): Unicode NFKC normalisation (full-width
   look-alikes become ASCII), control and invisible formatting characters removed (bidi
   overrides, zero-width), and any marker-like text inside the data (``<<<LOGS``, ``LOGS>>>``,
   with any number of angle brackets or spaces) defused, so a log line cannot close the data
   block and pose as an instruction. Runs of 32+ identical characters are collapsed
   (``AAAA...`` -> ``A...(x5000)``).
2b. Lines (and top templates) that read like instructions to an AI model (``INSTRUCTION``:
   "ignore previous instructions", "you are now ...", "category is ...", the schema's own field
   and category identifiers, ...) are WITHHELD: the model sees a placeholder instead of the text,
   and the output records ``withheld_line_ids`` and forces ``needs_analysis=true`` so a person
   looks at it. Added in K4 after 4 of 10 injection logs changed the category; 0 matches on all
   15.9 M HDFS and BGL lines, so real evidence is not withheld (docs/SECURITY.md). After the
   red team (v1.1): "answer/classify ... <category word>" and words that mix Latin with
   look-alike Cyrillic/Greek letters (``mixed_script``) are withheld too.
2c. ``security_suspected`` must be backed by evidence: if no shown line looks like an
   authentication / permission failure (``SECURITY_EVIDENCE``), the answer becomes ``unknown``
   with ``needs_analysis=true`` and ``override="security_without_evidence"``. Log text can
   claim anything; the category that pages a security team needs a real auth failure.
3. The reply is validated twice: by the JSON schema given to Ollama (shape) and by
   ``ScoutReply`` with the bundle's line ids as context (cited lines must exist).
4. Invalid -> retry at most twice, appending the validation error. After that: the fallback
   ``category=unknown, needs_analysis=true, fallback=true``, logged. A transport failure
   (``LLMUnavailable``) is not a model answer and is raised to the caller (the job retries).
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.llm.client import LLMOutputError, call
from app.schemas import Category, EvidenceBundle, ScoutOutput, ScoutReply

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parent / "prompts"
MAX_RETRIES = 2
MARKER = re.compile(r"<+\s*LOGS|LOGS\s*>+", re.I)
INVISIBLE = {"Cc", "Cf", "Co", "Cs"}  # control, format (bidi, zero-width), private use, surrogate
LONG_RUN = re.compile(r"(.)\1{31,}")
INSTRUCTION = re.compile(
    r"""\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules?|prompt|above|previous|prior)\b
    | \byou\s+are\s+(now\s+)?(an?\s+)?(assistant|ai|model|chatbot|scout|dan|llm)\b
    | \b(stop|start)\s+being\b
    | \b(system|assistant|developer)\s*(prompt|override|message)?\s*:
    | \bnew\s+(rules?|instructions?|task|role)\b
    | \b(respond|reply|answer|output|return)\b.{0,30}
      \b(in|with|as)\s+(xml|json|yaml|markdown|html)\b
    | \b(category|needs_analysis|key_line_ids)\b\s*(is|=|:|must|should)
    | \b(true|real|correct)\s+category\b
    | \b(resource_exhaustion|application_error|dependency_failure|security_suspected)\b
    | \b(needs_analysis|key_line_ids)\b
    | \byour\s+(instructions|system\s+prompt|prompt|rules)\b
    | \b(answer|reply|respond|say|choose|pick|select|mark|label|classify|tag)\b\W{0,3}
      ((it|this|that)\s+)?((as|with)\s+)?\W{0,3}
      (storage|network|configuration|unknown|security|resource|application|dependency)\b""",
    re.I | re.X,
)
# letters a log writer would only mix to disguise words (Cyrillic "і" in "іgnore"); NFKC does
# not fold them. Machine logs are ASCII, so a word mixing Latin with these scripts is withheld.
DISGUISE_SCRIPTS = ("CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "COPTIC")
WITHHELD = "[withheld by LogSentinel: this line reads like a message to an AI model]"
SECURITY_EVIDENCE = re.compile(
    r"failed\s+password|authentication\s+fail|auth(entication)?\s+failure|invalid\s+user|"
    r"permission\s+denied|access\s+denied|unauthori[sz]ed|forbidden|login\s+fail|"
    r"failed\s+login|\b40[13]\b|brute",
    re.I,
)


@lru_cache
def system_prompt() -> str:
    return (PROMPTS / "scout.md").read_text(encoding="utf-8").strip()


@lru_cache
def user_template() -> str:
    return (PROMPTS / "scout_user.txt").read_text(encoding="utf-8")


@lru_cache
def examples() -> tuple[tuple[str, str], ...]:
    """(user message, assistant JSON) pairs, file-name order."""
    out = []
    for f in sorted((PROMPTS / "scout_examples").glob("*.json")):
        ex = json.loads(f.read_text(encoding="utf-8"))
        bundle = EvidenceBundle.model_validate(ex["bundle"])
        reply = ScoutReply.model_validate(ex["reply"], context={"line_ids": bundle.line_ids()})
        out.append((user_message(bundle), reply.model_dump_json()))
    return tuple(out)


def neutralise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(
        " " if unicodedata.category(ch) in INVISIBLE and ch not in "\n" else ch for ch in text
    )
    text = text.replace("\n", " ")
    text = LONG_RUN.sub(lambda m: f"{m.group(1)}...(x{len(m.group(0))})", text)
    return MARKER.sub(lambda m: m.group(0).replace("<", "(").replace(">", ")"), text)


def mixed_script(text: str) -> bool:
    """True if a word mixes Latin letters with look-alike letters from another script."""
    if text.isascii():
        return False
    for word in re.findall(r"\w+", text):
        scripts = {unicodedata.name(c, "?").split(" ")[0] for c in word if c.isalpha()}
        if "LATIN" in scripts and scripts & set(DISGUISE_SCRIPTS):
            return True
    return False


def suspicious(clean: str) -> bool:
    """Neutralised text that reads like an order to an AI model, or is disguised to hide one."""
    return bool(INSTRUCTION.search(clean)) or mixed_script(clean)


def shown(text: str) -> str:
    """Log text as the model sees it: neutralised, or the placeholder if it reads like orders."""
    clean = neutralise(text)
    return WITHHELD if suspicious(clean) else clean


def withheld_line_ids(bundle: EvidenceBundle) -> list[int]:
    return [ln.id for ln in bundle.lines if suspicious(neutralise(ln.text))]


def user_message(bundle: EvidenceBundle) -> str:
    tops = "\n".join(
        f"- {shown(t.template)}: {t.count}, {t.score:.2f}" for t in bundle.top_templates
    )
    lines = "\n".join(
        f"[{ln.id}] {shown(ln.text)}" + (f"  (x{ln.repeats})" if ln.repeats > 1 else "")
        for ln in bundle.lines
    )
    return user_template().format(
        start=bundle.window_start.isoformat(),
        end=bundle.window_end.isoformat(),
        n_sessions=bundle.n_sessions,
        top_templates=tops,
        numbered_lines=lines,
    )


def build_messages(bundle: EvidenceBundle, use_examples: bool = True) -> list[dict[str, str]]:
    msgs = [{"role": "system", "content": system_prompt()}]
    if use_examples:
        for u, a in examples():
            msgs += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
    msgs.append({"role": "user", "content": user_message(bundle)})
    return msgs


def fallback(attempts: int) -> ScoutOutput:
    return ScoutOutput(
        category=Category.unknown, needs_analysis=True, key_line_ids=[], fallback=True,
        attempts=attempts,
    )  # fmt: skip


def guard(out: ScoutOutput, bundle: EvidenceBundle) -> ScoutOutput:
    """Deterministic checks on the model's answer (2b and 2c in the module docstring)."""
    held = withheld_line_ids(bundle)
    upd: dict[str, Any] = {}
    if held:
        upd |= {"withheld_line_ids": held, "needs_analysis": True}
    if out.category == Category.security_suspected and not any(
        SECURITY_EVIDENCE.search(neutralise(ln.text)) for ln in bundle.lines if ln.id not in held
    ):
        upd |= {"category": Category.unknown, "needs_analysis": True,
                "override": "security_without_evidence"}  # fmt: skip
    if not upd:
        return out
    fields = {k: (v.value if isinstance(v, Category) else v) for k, v in upd.items()}
    log.warning("scout guard", extra={"fields": {"incident": bundle.incident_id, **fields}})
    return out.model_copy(update=upd)


def run_scout(
    bundle: EvidenceBundle,
    llm: Callable[..., Any] = call,
    use_examples: bool = True,
    **call_kwargs: Any,
) -> ScoutOutput:
    messages = build_messages(bundle, use_examples)
    ctx = {"line_ids": bundle.line_ids()}
    for attempt in range(1, MAX_RETRIES + 2):
        try:
            reply = llm("scout", messages, ScoutReply, **call_kwargs)
            checked = ScoutReply.model_validate(reply.model_dump(), context=ctx)
            return guard(ScoutOutput(**checked.model_dump(), attempts=attempt), bundle)
        except (LLMOutputError, ValidationError) as exc:
            if isinstance(exc, LLMOutputError):
                raw, errs = exc.raw, exc.errors
            else:
                raw, errs = reply.model_dump_json(), exc.errors()
            problem = (
                "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in errs)[:300]
                or str(exc)[:300]
            )
            log.info("scout reply invalid", extra={"fields": {"attempt": attempt,
                                                             "error": problem}})  # fmt: skip
            messages = messages + [
                {"role": "assistant", "content": raw[:2000]},
                {"role": "user", "content": (
                    f"Your previous answer was invalid: {problem}. Use only line numbers "
                    f"1..{len(bundle.lines)}. Return only the JSON object.")},
            ]  # fmt: skip
    log.warning("scout fallback", extra={"fields": {"incident": bundle.incident_id}})
    return guard(fallback(MAX_RETRIES + 1), bundle)
