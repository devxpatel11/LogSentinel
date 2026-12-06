"""API-key helpers (C0).

A key is 32 random bytes from the operating system's CSPRNG (``secrets``), URL-safe encoded and
prefixed ``lsk_`` so leaked keys are easy to recognise in code scanners. Only its SHA-256 hash is
stored. A fast hash is fine here (unlike human passwords) because the key has ~256 bits of
entropy: there is no dictionary to guess from, so brute force is hopeless even at GPU speed.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

KEY_PREFIX = "lsk_"
MAX_KEY_LENGTH = 128  # longer header values are rejected before hashing


def generate_api_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def hashes_match(a: str, b: str) -> bool:
    """Constant-time comparison.

    Plain ``==`` stops at the first differing character, so its run time leaks how many leading
    characters were right; an attacker timing many requests could recover a secret piece by piece.
    ``hmac.compare_digest`` takes the same time wherever the difference is.
    """
    return hmac.compare_digest(a.encode(), b.encode())
