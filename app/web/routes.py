"""Minimal web interface (O1): incident list, incident detail, feedback buttons.

Scope decision: Jinja2 server-rendered pages with plain HTML forms and NO JavaScript (HTMX was the
masterbook's suggestion; without any script the Content-Security-Policy can forbid scripts
entirely, which is the strongest XSS mitigation). Security:

* Autoescape is ON for every template (``select_autoescape`` with html); log lines and model
  output are never passed through ``|safe``; the report is shown as escaped preformatted text.
* Login: the user pastes an API key once; it is checked like ``X-API-Key`` and the browser gets
  a signed, HttpOnly, SameSite=Strict session cookie holding only the key's id and an expiry
  (never the key). Revoked keys are rejected on every request.
* CSRF: every POST form carries a token derived (HMAC) from the session; a POST without the
  right token is rejected with 403. SameSite=Strict blocks cross-site POSTs as a second layer.
* Headers: CSP ``default-src 'self'; script-src 'none'``, frame-ancestors none, nosniff,
  no-referrer.
Presentation rules (masterbook O1): verdict beside every hypothesis; partial hypotheses carry a
visible PARTIAL label; hypotheses JUDGE rejected are listed separately as rejected, never as a
cause; a banner when the analysis fell back (LLM unavailable).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select

from app.api.deps import DbSession
from app.api.incidents import (
    FeedbackIn,
    FeedbackLabel,
    Status,
    detail,
    get_incident,
    list_incidents,
    save_feedback,
)
from app.core.errors import ApiError
from app.core.security import MAX_KEY_LENGTH, hash_api_key, hashes_match
from app.db.models import ApiKey
from app.schemas import Category

HERE = Path(__file__).resolve().parent
COOKIE = "ls_session"
CSP = ("default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")  # fmt: skip

env = Environment(
    loader=FileSystemLoader(HERE / "templates"),
    autoescape=select_autoescape(enabled_extensions=("html",), default=True),
    trim_blocks=True,
    lstrip_blocks=True,
)
router = APIRouter(prefix="/ui", include_in_schema=False)
_process_secret = secrets.token_hex(32)
SHARED_SECRET_KEY = "logsentinel:ui_dev_secret"


def _shared_dev_secret(app) -> str:  # type: ignore[no-untyped-def]
    """Without UI_SECRET, one random secret shared by every API process through Redis.

    Week 15 (P0) runs several uvicorn worker processes; a per-process secret would make a session
    signed by one process invalid in the next. SET NX makes the first process's random value win;
    the value is cached per process. If Redis is unreachable the process falls back to its own
    secret (single-process behaviour). Production must set UI_SECRET instead."""
    cached = getattr(app.state, "ui_dev_secret", None)
    if cached:
        return cached
    try:
        client = app.state.rate_limiter.client
        client.set(SHARED_SECRET_KEY, secrets.token_hex(32), nx=True)
        value = client.get(SHARED_SECRET_KEY)
        shared = value.decode() if isinstance(value, bytes) else value
    except Exception:  # Redis down or no limiter (tests): this process's own secret, not cached
        return _process_secret
    if not shared:
        return _process_secret
    app.state.ui_dev_secret = shared
    return shared


def _secret(request: Request) -> bytes:
    configured = request.app.state.settings.ui_secret
    return (configured or _shared_dev_secret(request.app)).encode()


def _sign(secret: bytes, payload: str) -> str:
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()


def make_session(request: Request, key_id: int) -> str:
    minutes = request.app.state.settings.ui_session_minutes
    payload = base64.urlsafe_b64encode(json.dumps(
        {"kid": key_id, "exp": int(time.time()) + 60 * minutes, "n": secrets.token_hex(8)}
    ).encode()).decode()  # fmt: skip
    return f"{payload}.{_sign(_secret(request), payload)}"


def read_session(request: Request) -> tuple[int, str] | None:
    raw = request.cookies.get(COOKIE, "")
    payload, _, sig = raw.partition(".")
    if not payload or not hmac.compare_digest(sig, _sign(_secret(request), payload)):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(payload))
    except ValueError:
        return None
    if data.get("exp", 0) < time.time():
        return None
    return int(data["kid"]), payload


def csrf_token(request: Request, payload: str) -> str:
    return _sign(_secret(request), f"csrf:{payload}")


class LoginRequired(Exception):
    pass


def current_user(request: Request, db: DbSession) -> tuple[ApiKey, str]:
    s = read_session(request)
    if s is None:
        raise LoginRequired
    key = db.get(ApiKey, s[0])
    if key is None or key.revoked_at is not None:
        raise LoginRequired
    return key, s[1]


User = Annotated[tuple[ApiKey, str], Depends(current_user)]


def page(name: str, http_status: int = 200, **ctx: object) -> HTMLResponse:
    resp = HTMLResponse(env.get_template(name).render(**ctx), status_code=http_status)
    return secure(resp)


def secure(resp: Response) -> Response:
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    return resp


def check_csrf(request: Request, payload: str, token: str) -> None:
    if not hmac.compare_digest(token or "", csrf_token(request, payload)):
        raise ApiError(403, "csrf_failed", "The form expired or did not come from this site.")


# ---- routes -------------------------------------------------------------------------------------
@router.get("")
def ui_root() -> Response:
    """The README and DEPLOY guide link to /ui; send it to the list (which asks for a login).
    Found by the Week 16 fresh-clone check: /ui itself was a 404."""
    return secure(RedirectResponse("/ui/incidents", status_code=303))


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request) -> HTMLResponse:
    return page("login.html", error=None)


@router.post("/login")
def login(
    request: Request, db: DbSession, api_key: Annotated[str, Form(max_length=MAX_KEY_LENGTH)]
):  # type: ignore[no-untyped-def]
    digest = hash_api_key(api_key.strip())
    row = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest))
    if row is None or row.revoked_at is not None or not hashes_match(row.key_hash, digest):
        return page("login.html", http_status=401, error="That key is not valid.")
    resp = RedirectResponse("/ui/incidents", status_code=303)
    resp.set_cookie(
        COOKIE,
        make_session(request, row.id),
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.ui_cookie_secure,
        max_age=60 * request.app.state.settings.ui_session_minutes,
        path="/ui",
    )
    return secure(resp)


@router.post("/logout")
def logout(request: Request, user: User, csrf: Annotated[str, Form()] = ""):  # type: ignore[no-untyped-def]
    check_csrf(request, user[1], csrf)
    resp = RedirectResponse("/ui/login", status_code=303)
    resp.delete_cookie(COOKIE, path="/ui")
    return secure(resp)


@router.get("/incidents", response_class=HTMLResponse)
def incident_list(
    request: Request, db: DbSession, user: User, status: str = "", category: str = "",
    cursor: str = "",
) -> HTMLResponse:  # fmt: skip
    st = status if status in Status.__members__ else None
    cat = category if category in {c.value for c in Category} else None
    rows, nxt = list_incidents(db, st, cat, limit=25, cursor=cursor or None)
    return page("list.html", rows=rows, next_cursor=nxt, status=st or "", category=cat or "",
                statuses=list(Status.__members__), categories=[c.value for c in Category],
                csrf=csrf_token(request, user[1]))  # fmt: skip


@router.get("/incidents/{incident_id}", response_class=HTMLResponse)
def incident_page(request: Request, incident_id: str, db: DbSession, user: User) -> HTMLResponse:
    row = get_incident(db, incident_id)
    d = detail(db, row)
    lines = {ln.id: ln for ln in d.lines}
    kept = [h for h in d.hypotheses if h.kept]
    rejected = [h for h in d.hypotheses if not h.kept]
    return page("detail.html", inc=d, lines=lines, kept=kept, rejected=rejected,
                labels=[x.value for x in FeedbackLabel], csrf=csrf_token(request, user[1]),
                saved=request.query_params.get("saved"))  # fmt: skip


@router.post("/incidents/{incident_id}/feedback")
def incident_feedback(
    request: Request, incident_id: str, db: DbSession, user: User,
    label: Annotated[FeedbackLabel, Form()],
    hypothesis_id: Annotated[str, Form(max_length=2)] = "",
    note: Annotated[str, Form(max_length=500)] = "",
    csrf: Annotated[str, Form()] = "",
):  # type: ignore[no-untyped-def]  # fmt: skip
    check_csrf(request, user[1], csrf)
    row = get_incident(db, incident_id)
    body = FeedbackIn(hypothesis_id=hypothesis_id or None, label=label, note=note.strip() or None)
    save_feedback(db, row, body, user[0].id)
    saved = hypothesis_id or "incident"
    return secure(RedirectResponse(f"/ui/incidents/{incident_id}?saved={saved}", status_code=303))


def install(app) -> None:  # type: ignore[no-untyped-def]
    """Mount the pages, the stylesheet and the login redirect."""
    from fastapi.responses import RedirectResponse as Redirect

    app.include_router(router)
    app.mount("/ui/static", StaticFiles(directory=HERE / "static"), name="ui-static")

    @app.exception_handler(LoginRequired)
    async def _to_login(request: Request, exc: LoginRequired):  # type: ignore[no-untyped-def]
        return secure(Redirect("/ui/login", status_code=303))
