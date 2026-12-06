"""Masking rules applied before template mining (D2/D3), used for the drain3 adapter.

Masking replaces obviously variable tokens (IPs, block IDs, hex, numbers) with a named
placeholder before the parser compares tokens, so ``blk_123`` and ``blk_456`` look identical.
For a fair comparison in D2, your own parser (D1) should mask the same four shapes; record any
difference in docs/LOGS.md.

Order matters: specific shapes first (an IP contains numbers; a block ID contains a number).
"""

from __future__ import annotations

# (name, regex). Lookarounds instead of \b so "blk_-123" and "/10.0.0.1:5001" are handled.
MASKS: list[tuple[str, str]] = [
    ("IP", r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.])"),
    ("BLK", r"blk_-?\d+"),
    ("HEX", r"(?<![\w])0x[0-9a-fA-F]+(?![\w])"),
    ("NUM", r"(?<![\w.\-])[-+]?\d+(?![\w.])"),
]
