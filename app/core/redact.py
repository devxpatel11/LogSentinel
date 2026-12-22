"""Deterministic redaction of personal data and secrets before storage (C2).

    redact(line: str) -> str

Pure function: no I/O, no randomness, no network, no LLM. The same input always gives the same
output, so its behaviour can be tested exhaustively and audited. The ingest endpoint calls it on
every line before the line reaches the database.

What is replaced (rule order matters: specific shapes first, so a token inside a URL or an e-mail
domain is not half-redacted by a later, more general rule):

    1. secrets with a label   Bearer <x>, Basic <x>, password=<x>, api_key: <x>, client_secret=<x>
    2. self-describing tokens JWTs (eyJ...), our API keys (lsk_...), AWS access key ids (AKIA...)
    3. e-mail addresses       -> <EMAIL>
    4. IPv6 addresses         -> <IP>   (except ::1 loopback)
    5. public IPv4 addresses  -> <IP>
    6. hex strings of 32+     -> <TOKEN>  (session ids, API keys, hashes)

Deliberately NOT redacted (see docs/SECURITY.md): private, loopback and link-local IPv4 addresses
(10/8, 172.16/12, 192.168/16, 127/8, 169.254/16). They identify cluster nodes, which root-cause
analysis needs, and they do not identify a person. HDFS block IDs, timestamps and ports are never
touched.

Regex redaction is best-effort: obfuscated addresses ("alice at example dot com"), secrets split by
spaces, unicode look-alikes and unlabelled short secrets are known gaps (tests/test_redact.py).
"""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache

REDACTION_IMPLEMENTED = True

EMAIL, IP, TOKEN = "<EMAIL>", "<IP>", "<TOKEN>"

# 1. Labelled secrets: keep the label so the line stays readable, replace only the value.
_AUTH_SCHEME = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9\-._~+/]+=*")
_KEY_VALUE = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|client_secret|api[_-]?key|access[_-]?token"
    r"|auth[_-]?token|refresh[_-]?token|private[_-]?key)"
    r"(\"?\s*[=:]\s*\"?)"  # separator, optionally around JSON-style quotes
    r"[^\s\"',;&]+"
)

# 2. Tokens recognisable by their own shape.
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}")
_LSK = re.compile(r"\blsk_[A-Za-z0-9_-]{20,}")
_AWS_KEY_ID = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")

# 3. E-mail: local part, @, domain with at least one dot and a 2+ letter top-level domain.
_EMAIL = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)

# 4. IPv6: full 8-group form, or a compressed form containing "::" with at least one group.
_H = r"[0-9A-Fa-f]{1,4}"
_IPV6 = re.compile(
    rf"(?<![\w:.])(?:"
    rf"(?:{_H}:){{7}}{_H}"  # full form
    rf"|(?:{_H}:){{1,6}}:(?:{_H}(?::{_H}){{0,5}})?"  # a:b::  a::b  a:b::c:d
    rf"|::{_H}(?::{_H}){{0,6}}"  # ::1  ::ffff:...
    rf")(?![\w:])"
)

# 5. IPv4: four 1-3 digit groups, not part of a longer dotted or word token.
_IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?!\w|\.\d)")  # "8.8.8.8." at end is ok

# 6. Long hex strings (32+), not part of a longer word.
_HEX = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{32,}(?![0-9A-Za-z])")


# Explicit list: ipaddress.is_private also covers documentation ranges such as 203.0.113.0/24,
# which must NOT be kept (they stand in for real public addresses in examples).
_INTERNAL_V4 = [
    ipaddress.IPv4Network(n)
    for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16")
]


@lru_cache(maxsize=4096)  # P0: logs repeat the same node addresses; parsing each was the top cost
def _ipv4_text(text: str) -> str:
    try:
        addr = ipaddress.IPv4Address(text)
    except ValueError:  # e.g. 999.1.1.1: not an address, leave it
        return text
    if any(addr in net for net in _INTERNAL_V4):
        return text  # internal node address: kept on purpose (docs/SECURITY.md)
    return IP


def _ipv4(match: re.Match[str]) -> str:
    return _ipv4_text(match.group(0))


def _ipv6(match: re.Match[str]) -> str:
    text = match.group(0)
    try:
        addr = ipaddress.IPv6Address(text)
    except ValueError:
        return text
    return text if addr.is_loopback else IP


def redact(line: str) -> str:
    line = _AUTH_SCHEME.sub(lambda m: f"{m.group(1)} {TOKEN}", line)
    line = _KEY_VALUE.sub(lambda m: f"{m.group(1)}{m.group(2)}{TOKEN}", line)
    # P0: these four patterns contain a fixed, case-sensitive literal; skipping the regex when the
    # literal is absent cannot change the result and halves the redaction time per batch.
    if "eyJ" in line:
        line = _JWT.sub(TOKEN, line)
    if "lsk_" in line:
        line = _LSK.sub(TOKEN, line)
    if "AKIA" in line or "ASIA" in line:
        line = _AWS_KEY_ID.sub(TOKEN, line)
    if "@" in line:
        line = _EMAIL.sub(EMAIL, line)
    line = _IPV6.sub(_ipv6, line)
    line = _IPV4.sub(_ipv4, line)
    line = _HEX.sub(TOKEN, line)
    return line
