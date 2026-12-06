"""GET /v1/whoami: the smallest protected route; shows which key authenticated (C0)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import RateLimitedKey

router = APIRouter(prefix="/v1", tags=["auth"])


class WhoAmI(BaseModel):
    api_key_id: int
    name: str


@router.get(
    "/whoami",
    response_model=WhoAmI,
    responses={401: {"description": "Missing, unknown or revoked API key"}, 429: {}},
)
def whoami(api_key: RateLimitedKey) -> WhoAmI:
    return WhoAmI(api_key_id=api_key.id, name=api_key.name)
