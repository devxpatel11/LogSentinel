"""One error format for every response (C4).

    {"error": {"code": "...", "message": "...", "request_id": "..."}}

Validation errors add ``details`` (field location and message only; never the submitted value,
which could contain log lines with personal data). Unexpected errors are answered by
RequestContextMiddleware with code ``internal_error`` and no stack trace.

Database unavailable (P1, Week 15): SQLAlchemy's ``OperationalError`` (connection refused or
terminated, server restarting, deadlock) is answered with 503 ``service_unavailable`` and
``Retry-After``, not 500: the request did not commit, and resending it with the same idempotency
key is safe (C1). Seen in the P1 "Postgres restart" scenario.
"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import error_body

CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


class ApiError(HTTPException):
    """An HTTP error with an explicit machine-readable code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=message, headers=headers)
        self.code = code
        self.details = details


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _json(
    request: Request,
    status: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    body = error_body(code, message, _request_id(request))
    if details:
        body["error"]["details"] = details
    return JSONResponse(body, status_code=status, headers=headers)


def safe_details(errors: list[dict[str, Any]], limit: int = 20) -> list[dict[str, Any]]:
    """Keep only where and what; drop 'input' and 'ctx' (may echo user data)."""
    out = []
    for err in errors[:limit]:
        loc = [p for p in err.get("loc", ()) if p != "body"]
        out.append({"loc": loc, "msg": str(err.get("msg", "invalid"))[:200]})
    return out


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = getattr(exc, "code", None) or CODES.get(exc.status_code, "error")
    if isinstance(exc.detail, str):
        message = exc.detail
    else:
        try:
            message = HTTPStatus(exc.status_code).phrase
        except ValueError:
            message = "Error"
    return _json(
        request,
        exc.status_code,
        code,
        message,
        headers=getattr(exc, "headers", None),
        details=getattr(exc, "details", None),
    )


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return _json(
        request,
        422,
        "validation_error",
        "Request body or parameters are invalid.",
        details=safe_details(list(exc.errors())),
    )


DB_RETRY_AFTER_S = 5
log = logging.getLogger("logsentinel.errors")


async def database_unavailable_handler(request: Request, exc: OperationalError) -> JSONResponse:
    log.warning(
        "database unavailable",
        extra={"request_id": _request_id(request), "fields": {"error": type(exc.orig).__name__}},
    )
    return _json(
        request,
        503,
        "service_unavailable",
        "Database temporarily unavailable; retry with the same idempotency key.",
        headers={"Retry-After": str(DB_RETRY_AFTER_S)},
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(OperationalError, database_unavailable_handler)  # type: ignore[arg-type]
