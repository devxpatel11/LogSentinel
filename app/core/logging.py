"""JSON logging and the request-context middleware (B0, C4).

One JSON object per line on stdout. The access log records method, path, status, duration and
request ID only: never request bodies, query strings or headers (they can hold API keys or PII).
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

ACCESS_LOGGER = "logsentinel.access"
MAX_LOGGED_PATH = 256
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9\-]{8,64}$")


class JsonFormatter(logging.Formatter):
    """Format a LogRecord as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        rid = getattr(record, "request_id", None) or request_id_var.get()
        if rid:
            payload["request_id"] = rid
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info:
            # Stack traces go to the server log only, never to clients.
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Send all 'logsentinel.*' loggers to stdout as JSON. Safe to call more than once."""
    root = logging.getLogger("logsentinel")
    root.setLevel(level.upper())
    if not any(getattr(h, "_logsentinel", False) for h in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        handler._logsentinel = True  # type: ignore[attr-defined]
        root.addHandler(handler)


def new_request_id(incoming: str | None) -> str:
    """Reuse a well-formed incoming X-Request-ID, else create one (never trust arbitrary text)."""
    if incoming and _SAFE_REQUEST_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex


def error_body(code: str, message: str, request_id: str | None) -> dict[str, Any]:
    """The one error shape used by every error response (C4)."""
    return {"error": {"code": code, "message": message, "request_id": request_id}}


class RequestContextMiddleware:
    """Pure ASGI middleware: request ID, access log line, and a last-resort 500 handler.

    It is pure ASGI (not BaseHTTPMiddleware) so that it also sees unhandled exceptions and can
    answer them in the standard error shape with the request ID, without leaking a stack trace.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.log = logging.getLogger(ACCESS_LOGGER)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = None
        for name, value in scope.get("headers", []):
            if name == b"x-request-id":
                incoming = value.decode("latin-1")
                break
        rid = new_request_id(incoming)
        scope.setdefault("state", {})["request_id"] = rid
        token = request_id_var.set(rid)

        status = 500
        started = False
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                MutableHeaders(scope=message).append("X-Request-ID", rid)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            self.log.exception("unhandled error", extra={"request_id": rid})
            if started:  # response already began; nothing safe to send
                raise
            body = json.dumps(error_body("internal_error", "Internal server error.", rid)).encode()
            await send_wrapper(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            self.log.info(
                "request",
                extra={
                    "request_id": rid,
                    "fields": {
                        "method": scope.get("method"),
                        "path": str(scope.get("path", ""))[:MAX_LOGGED_PATH],
                        "status": status,
                        "duration_ms": duration_ms,
                    },
                },
            )
            request_id_var.reset(token)
