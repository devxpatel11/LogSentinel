"""Request-body size limit (C1): 413 before the whole body is read into memory.

Two checks: a declared Content-Length above the limit is refused immediately; a body without
Content-Length (chunked) is counted while it streams and refused once it crosses the limit.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ApiError


def _too_large(max_bytes: int) -> ApiError:
    return ApiError(413, "payload_too_large", f"Request body exceeds {max_bytes} bytes.")


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        for name, value in scope.get("headers", []):
            if name == b"content-length":
                declared = value.decode("latin-1").strip()
                if not declared.isdigit() or int(declared) > self.max_bytes:
                    await self._reject(scope, receive, send)
                    return
                break

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    # FastAPI re-raises HTTPExceptions from body reading -> our 413 handler.
                    raise _too_large(self.max_bytes)
            return message

        await self.app(scope, limited_receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Answer through the normal error handler so the response has the standard shape.
        from starlette.requests import Request

        from app.core.errors import http_exception_handler

        response = await http_exception_handler(Request(scope, receive), _too_large(self.max_bytes))
        await response(scope, receive, send)
