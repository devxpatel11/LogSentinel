"""Shared FastAPI dependencies: API-key authentication (C0) and rate limiting (C3)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request, Response, Security
from fastapi.security import APIKeyHeader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.ratelimit import RateLimiter, RateLimiterUnavailable
from app.core.security import MAX_KEY_LENGTH, hash_api_key, hashes_match
from app.db.models import ApiKey
from app.db.session import get_db

# auto_error=False: we raise our own 401 in the standard error shape.
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def _unauthorized() -> ApiError:
    # Same message for missing, unknown and revoked keys: never reveal whether a key exists.
    return ApiError(
        401,
        "unauthorized",
        "Invalid or missing API key.",
        headers={"WWW-Authenticate": "ApiKey"},
    )


def require_api_key(
    db: DbSession,
    key: Annotated[str | None, Security(api_key_header)] = None,
) -> ApiKey:
    """Authenticate the caller. Neither the key nor its hash is ever logged."""
    if not key or len(key) > MAX_KEY_LENGTH:
        raise _unauthorized()
    digest = hash_api_key(key)
    row = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest))
    if row is None or row.revoked_at is not None or not hashes_match(row.key_hash, digest):
        raise _unauthorized()
    return row


CurrentKey = Annotated[ApiKey, Depends(require_api_key)]


def enforce_rate_limit(request: Request, response: Response, api_key: CurrentKey) -> ApiKey:
    """Fixed-window limit per API key; 429 with Retry-After above the limit."""
    limiter: RateLimiter = request.app.state.rate_limiter
    try:
        decision = limiter.hit(api_key.id)
    except RateLimiterUnavailable:
        raise ApiError(
            503, "service_unavailable", "Rate limiter unavailable; try again later."
        ) from None
    headers = {
        "X-RateLimit-Limit": str(decision.limit),
        "X-RateLimit-Remaining": str(decision.remaining),
    }
    if not decision.allowed:
        headers["Retry-After"] = str(decision.retry_after)
        raise ApiError(429, "rate_limited", "Rate limit exceeded.", headers=headers)
    response.headers.update(headers)
    return api_key


RateLimitedKey = Annotated[ApiKey, Depends(enforce_rate_limit)]
