"""Deterministic fact checker for SCRIBE's reports (M1). No model involved.

Extracted from the report and each checked VERBATIM against the full input SCRIBE received
(whitespace normalised):

* timestamps (ISO dates with times, or HH:MM:SS) - removed from the text before numbers are taken,
  so the digits of a time are not checked twice;
* numbers, including decimals and thousands separators (``1,234``); a number counts as present only
  as a whole number in the input: ``50`` is NOT found inside ``500`` or ``50.5`` (substring trap);
* a dotted run of digits (``2005.06.03``, a version ``1.2.3``) is ONE token and is checked whole, so
  a date copied verbatim is not split into ``2005.06`` and rejected (bug found in the Week 12
  end-to-end runs: BGL dates and ``2005-06-03-17.36.12.675872`` stamps were false violations);
* text inside backticks or double quotes (hostnames, error strings, identifiers).

Ignored: Markdown heading lines (``## 1. Summary``), list markers at the start of a line (``1.``),
and line references written as ``line 3`` / ``lines 2 and 5`` are still numbers and still checked
(line numbers are in the input, so they pass when they are real).
Returns a list of violations; empty = the report adds no number, time or quoted token.
"""

from __future__ import annotations

import re

TIMESTAMP = re.compile(
    r"\b\d{4}-\d{2}-\d{2}-\d{2}\.\d{2}\.\d{2}(?:\.\d+)?"  # BGL: 2005-06-03-15.42.50.675872
    r"|\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
    r"|\b\d{2}:\d{2}:\d{2}(?:\.\d+)?\b"
)
NUMBER = re.compile(
    r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w])|(?<![\w.])\d+(?:\.\d+)*(?![\w])"
)
QUOTED = re.compile(r"`([^`\n]{1,200})`|\"([^\"\n]{1,200})\"|“([^”\n]{1,200})”")
LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.M)
_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip()


def _number_in(num: str, source: str) -> bool:
    """Whole-number match: not preceded/followed by a digit, a letter, or a decimal part."""
    pat = re.compile(rf"(?<![\w.]){re.escape(num)}(?![\w]|\.\d)")
    return bool(pat.search(source))


def check_report(report: str, source: str) -> list[str]:
    src = _norm(source)
    body = "\n".join(ln for ln in report.splitlines() if not ln.lstrip().startswith("#"))
    body = LIST_MARKER.sub(" ", body)
    violations: list[str] = []
    for m in QUOTED.finditer(body):
        token = _norm(next(g for g in m.groups() if g is not None))
        if token and token not in src:
            violations.append(f"quoted text not in input: {token[:80]!r}")
    unquoted = QUOTED.sub(" ", body)
    for ts in TIMESTAMP.findall(unquoted):
        if ts not in src:
            violations.append(f"timestamp not in input: {ts}")
    for num in NUMBER.findall(TIMESTAMP.sub(" ", unquoted)):
        num = num.rstrip(".")
        if not _number_in(num, src):
            violations.append(f"number not in input: {num}")
    return list(dict.fromkeys(violations))
