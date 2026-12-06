"""C2: redaction tests.

Part 1 is the masterbook's 30-line table: 15 lines with sensitive data (each must change exactly as
expected) and 15 normal lines (each must come back unchanged). False positives and negatives on this
table are counted by ``test_table_error_counts`` and recorded in docs/SECURITY.md.

Part 2 is the CRITIC attack set (15 lines that try to slip through, 10 normal lines that try to get
wrongly redacted). Lines the function is known NOT to handle are marked ``strict=True`` xfail with
the reason, so a future fix makes the test fail loudly and the documented gap list gets updated.
"""

from __future__ import annotations

import pytest

from app.core.redact import REDACTION_IMPLEMENTED, redact

SENSITIVE: list[tuple[str, str]] = [
    ("login failed for alice.smith@example.com", "login failed for <EMAIL>"),
    ("notify ops+pager@mail.corp.example.org now", "notify <EMAIL> now"),
    ("request from 203.0.113.45 rejected", "request from <IP> rejected"),
    ("client 8.8.8.8:53 timed out", "client <IP>:53 timed out"),
    ("Authorization: Bearer abc.DEF-123_xyz~", "Authorization: Bearer <TOKEN>"),
    ("auth header Basic dXNlcjpwYXNz==", "auth header Basic <TOKEN>"),
    ("session 9f86d081884c7d659a2feaa0c55ad015 created", "session <TOKEN> created"),
    (
        "sha256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 ok",
        "sha256 <TOKEN> ok",
    ),
    ("db connect password=Hunter2! user=app", "db connect password=<TOKEN> user=app"),
    ('{"api_key": "sk-live-1234567890"}', '{"api_key": "<TOKEN>"}'),
    (
        "token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.sflKxwRJSMeKKF2QT4fwpM sent",
        "token <TOKEN> sent",
    ),
    ("key lsk_q3Vt0Zr8yX2pLmN4bC6dE8fG1hJ9kL0m used", "key <TOKEN> used"),
    ("aws AKIAIOSFODNN7EXAMPLE leaked", "aws <TOKEN> leaked"),
    ("peer 2001:db8:85a3::8a2e:370:7334 connected", "peer <IP> connected"),
    ("mail bob@example.io from 198.51.100.7.", "mail <EMAIL> from <IP>."),
]

NORMAL: list[str] = [
    "PacketResponder 1 for block blk_38865049064139660 terminating",
    "Deleting block blk_-1608999687919862906 file /mnt/hadoop/dfs/data/current/subdir49/blk_-160",
    "Receiving block blk_5792489080791696128 src: /10.251.30.6:33145 dest: /10.251.30.6:50010",
    "081109 203615 148 INFO dfs.DataNode$PacketResponder: Received block",
    "2026-12-06T10:15:30Z job finished in 1234 ms",
    "listening on port 8080, backlog 511",
    "router 192.168.1.1 is up",
    "loopback 127.0.0.1 ok; link-local 169.254.10.20 ok; vpn 172.20.3.4 ok",
    "RAS KERNEL INFO generating core.2275",
    "instruction cache parity error corrected at 0x0b1c2d3e",
    "time 10:00:00 and 23:59:59 are fine",
    "user count=42 retries=3 status=OK",
    "commit a1b2c3d deployed",  # short hex (7 chars) is not a token
    "BLOCK* NameSystem.allocateBlock: /user/root/rand/_temporary/part-00590. blk_-17274750992",
    "mac 00:1a:2b:3c:4d:5e seen",  # documented: MAC addresses are kept (not a person)
]


def test_flag_is_set() -> None:
    assert REDACTION_IMPLEMENTED is True


@pytest.mark.parametrize(("line", "expected"), SENSITIVE)
def test_sensitive_lines_are_redacted(line: str, expected: str) -> None:
    assert redact(line) == expected


@pytest.mark.parametrize("line", NORMAL)
def test_normal_lines_unchanged(line: str) -> None:
    assert redact(line) == line


def test_table_error_counts() -> None:
    """FN = sensitive line not fully redacted; FP = normal line changed. Recorded in SECURITY.md."""
    false_negatives = sum(redact(line) != expected for line, expected in SENSITIVE)
    false_positives = sum(redact(line) != line for line in NORMAL)
    assert (len(SENSITIVE), len(NORMAL)) == (15, 15)
    assert (false_negatives, false_positives) == (0, 0)


def test_deterministic_and_idempotent() -> None:
    for line, _ in SENSITIVE:
        once = redact(line)
        assert redact(line) == once
        assert redact(once) == once  # redacting twice changes nothing


def test_long_line_is_fast() -> None:
    import time

    line = ("x" * 50 + " ") * 160  # ~8 KB, the ingest maximum
    t = time.perf_counter()
    for _ in range(100):
        redact(line)
    assert time.perf_counter() - t < 1.0  # no catastrophic backtracking


# ---- Part 2: CRITIC attack lines -------------------------------------------------------------
GAP = "known gap, documented in docs/SECURITY.md"

ATTACK_SHOULD_REDACT: list[tuple[str, str, str | None]] = [
    # (line, substring that must disappear, xfail reason or None)
    ("contact ALICE@EXAMPLE.COM", "ALICE@EXAMPLE.COM", None),
    ("<alice@example.com>", "alice@example.com", None),
    ("to: a.b-c_d+e@sub-1.example.co.uk", "a.b-c_d+e@sub-1.example.co.uk", None),
    ("ip=203.0.113.9,next", "203.0.113.9", None),
    ("compressed v6 2001:db8::1 here", "2001:db8::1", None),
    ("mapped ::ffff:c000:280 v6", "::ffff:c000:280", None),
    ("bearer lowercase-token-value", "lowercase-token-value", None),
    ("PASSWORD : s3cr3t", "s3cr3t", None),
    ("client_secret=abc123def456", "abc123def456", None),
    ("UPPER HEX 9F86D081884C7D659A2FEAA0C55AD015", "9F86D081884C7D659A2FEAA0C55AD015", None),
    ("alice at example dot com", "alice at example dot com", f"obfuscated e-mail: {GAP}"),
    ("alice@example。com", "alice@example。com", f"unicode full stop: {GAP}"),
    ("token split 9f86d081 884c7d65 9a2feaa0 c55ad015", "9f86d081 884c7d65", f"split: {GAP}"),
    ("ip in words: two-oh-three dot zero dot one-one-three", "two-oh-three", f"spelled: {GAP}"),
    ("short secret pin 4821 for alice", "4821", f"unlabelled short secret: {GAP}"),
]

ATTACK_MUST_NOT_CHANGE: list[tuple[str, str | None]] = [
    ("C++ std::vector<int> resized", None),
    ("ratio 3:2 and range 1::5", f"1::5 is a valid IPv6 address: false positive, {GAP}"),
    ("blk_-9223372036854775808 at the long minimum", None),
    ("timestamp 1733480000123 epoch ms", None),
    ("path /var/log/app.2026-12-06.log rotated", None),
    ("email-like but not: user@localhost", None),
    ("version 10.2.3.4 is internal", None),  # private range: kept by design
    ("BGL core.2275 at 0x00000ff4", None),
    ("password policy updated", None),  # label without a value
    ("software version 2.7.1.0 released", f"looks like a public IPv4: false positive, {GAP}"),
]


@pytest.mark.parametrize(
    ("line", "secret"),
    [
        pytest.param(line, secret, marks=pytest.mark.xfail(reason=why, strict=True))
        if why
        else pytest.param(line, secret)
        for line, secret, why in ATTACK_SHOULD_REDACT
    ],
)
def test_critic_lines_redacted(line: str, secret: str) -> None:
    assert secret not in redact(line)


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(line, marks=pytest.mark.xfail(reason=why, strict=True)) if why else line
        for line, why in ATTACK_MUST_NOT_CHANGE
    ],
)
def test_critic_lines_unchanged(line: str) -> None:
    assert redact(line) == line
