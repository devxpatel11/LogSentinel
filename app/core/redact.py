"""Deterministic PII redaction (C2) -- STUDENT TASK, AI level L0.

Contract (from the masterbook, C2):
    redact(line: str) -> str
    Replace e-mail addresses with <EMAIL>, IPv4 addresses with <IP>, hex tokens of 32+ characters
    and secrets after the word "Bearer" with <TOKEN>. Lines without sensitive data must come back
    unchanged (HDFS block IDs such as blk_-1608999687919862906, timestamps, port numbers).

The ingest endpoint already calls this function on every line before storage, so as soon as you
implement it, redaction is live. Until then it returns the line unchanged and
``REDACTION_IMPLEMENTED`` is False (reported in docs/SECURITY.md as a known gap).

Your steps: write the patterns here; build the 30-line table in tests/test_redact.py (15 sensitive,
15 normal); measure false positives/negatives; document deliberate non-redactions in
docs/SECURITY.md. Resources: https://docs.python.org/3/library/re.html and https://regex101.com
"""

from __future__ import annotations

REDACTION_IMPLEMENTED = False


def redact(line: str) -> str:
    # TODO(student, C2): implement. Pure function, no I/O, deterministic.
    return line
