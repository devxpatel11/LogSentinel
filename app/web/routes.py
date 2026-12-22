"""Web interface (O1, extended after release): a public home page that explains the project, and,
after login, an overview, the incident list and detail with feedback, runbook search and a form
to send log lines.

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
* Animations are CSS only (no script); ``prefers-reduced-motion`` switches them off.
Presentation rules (masterbook O1): verdict beside every hypothesis; partial hypotheses carry a
visible PARTIAL label; hypotheses JUDGE rejected are listed separately as rejected, never as a
cause; a banner when the analysis fell back (LLM unavailable).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import secrets
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import ValidationError
from sqlalchemy import func, select

from app.api.deps import DbSession
from app.api.incidents import (
    FeedbackIn,
    FeedbackLabel,
    Status,
    detail,
    get_incident,
    list_incidents,
    save_feedback,
    verified,
)
from app.api.ingest import EventIn, IngestRequest, ingest
from app.api.runbooks import search_runbooks
from app.core.errors import ApiError
from app.core.ratelimit import RateLimiterUnavailable
from app.core.security import MAX_KEY_LENGTH, hash_api_key, hashes_match
from app.db.models import ApiKey, Incident, IngestBatch, ModelVersion, Source
from app.llm.config import get_models_config
from app.schemas import Category

HERE = Path(__file__).resolve().parent
COOKIE = "ls_session"
# The slim Python image has no system MIME table entry for .woff2, so StaticFiles would send the
# fonts as application/octet-stream; say what they are.
mimetypes.add_type("font/woff2", ".woff2")

CSP = ("default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")  # fmt: skip

env = Environment(
    loader=FileSystemLoader(HERE / "templates"),
    autoescape=select_autoescape(enabled_extensions=("html",), default=True),
    trim_blocks=True,
    lstrip_blocks=True,
)


def pct(n: float, top: float) -> int:
    """n as a share of top, rounded to a 5% step for the bar classes w0..w100 (a CSS class, not an
    inline style: the Content-Security-Policy allows no inline styles). Never 0 for n > 0."""
    if top <= 0 or n <= 0:
        return 0
    return max(5, min(100, 5 * round(20 * n / top)))


env.filters["pct"] = pct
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


# The builder's public profiles, shown in the footer of every page and on the home page.
BUILDER = {
    "name": "devxpatel",
    "github": "https://github.com/devxpatel11",
    "linkedin": "https://linkedin.com/in/growyourbusinesswithdev",
    "x": "https://x.com/devxpatel11",
    "x_handle": "@devxpatel11",
    "portfolio": "https://devxpatel.site",
    "portfolio_label": "devxpatel.site",
    "repo": "https://github.com/devxpatel11/LogSentinel",
}
STEPS = ["TRIAGE", "ANALYSE", "VERIFY", "REPORT", "DONE"]  # orchestrator states, in order
REFRESH_SECONDS = 10  # pages showing work in progress reload themselves (no script needed)


def page(name: str, http_status: int = 200, **ctx: object) -> HTMLResponse:
    ctx.setdefault("builder", BUILDER)
    ctx.setdefault("nav", "")
    ctx.setdefault("root", "/ui")  # where the home page lives ("/" in the static showcase copy)
    ctx.setdefault("showcase", False)  # True only for scripts/export_site.py
    resp = HTMLResponse(env.get_template(name).render(**ctx), status_code=http_status)
    return secure(resp)


def llm_team() -> dict[str, str]:
    """Role -> model name from configs/models.yaml (what actually runs, not a hard-coded list)."""
    return {k: v.model.split("/", 1)[-1] for k, v in get_models_config().roles.items()}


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
@router.get("", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    """Public home page: what LogSentinel does and how, in plain words (no login, no database).
    The README and DEPLOY guide link to /ui (a 404 until the Week 16 fresh-clone check)."""
    s = read_session(request)
    return page("home.html", nav="home", signed_in=s is not None,
                csrf=csrf_token(request, s[1]) if s else None, team=llm_team())  # fmt: skip


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request) -> HTMLResponse:
    return page("login.html", nav="login", error=None)


@router.post("/login")
def login(
    request: Request, db: DbSession, api_key: Annotated[str, Form(max_length=MAX_KEY_LENGTH)]
):  # type: ignore[no-untyped-def]
    digest = hash_api_key(api_key.strip())
    row = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest))
    if row is None or row.revoked_at is not None or not hashes_match(row.key_hash, digest):
        return page("login.html", nav="login", http_status=401, error="That key is not valid.")
    resp = RedirectResponse("/ui/overview", status_code=303)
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
    busy = any(r.status in ("pending", "analysing") for r in rows)
    return page("list.html", nav="incidents", rows=rows, next_cursor=nxt, status=st or "",
                category=cat or "", statuses=list(Status.__members__),
                categories=[c.value for c in Category], csrf=csrf_token(request, user[1]),
                refresh=REFRESH_SECONDS if busy else None)  # fmt: skip


@router.get("/incidents/{incident_id}", response_class=HTMLResponse)
def incident_page(request: Request, incident_id: str, db: DbSession, user: User) -> HTMLResponse:
    row = get_incident(db, incident_id)
    d = detail(db, row)
    lines = {ln.id: ln for ln in d.lines}
    kept = [h for h in d.hypotheses if h.kept]
    rejected = [h for h in d.hypotheses if not h.kept]
    busy = d.status in ("pending", "analysing")
    return page("detail.html", nav="incidents", inc=d, lines=lines, kept=kept, rejected=rejected,
                labels=[x.value for x in FeedbackLabel], csrf=csrf_token(request, user[1]),
                saved=request.query_params.get("saved"), steps=progress(d),
                refresh=REFRESH_SECONDS if busy else None, team=llm_team())  # fmt: skip


def progress(d) -> list[dict[str, str]]:  # type: ignore[no-untyped-def]
    """The five analysis steps with their state (done / now / todo / skipped) from the trace."""
    reached = [t.to_state for t in d.trace]
    if d.status == "fallback" or "FALLBACK" in reached:
        last = next((x for x in reversed(reached) if x in STEPS), None)
        upto = STEPS.index(last) if last else -1
        marks = ["done" if i < upto else ("stopped" if i == upto else "skipped") for i in range(5)]
        return [{"name": n, "state": m} for n, m in zip(STEPS, marks, strict=True)]
    if d.status == "done":
        return [{"name": n, "state": "done"} for n in STEPS]
    if not reached:  # pending: waiting for the analysis worker
        return [{"name": n, "state": "todo"} for n in STEPS]
    cur = STEPS.index(reached[-1]) if reached[-1] in STEPS else 0
    return [{"name": n, "state": "done" if i < cur else ("now" if i == cur else "todo")}
            for i, n in enumerate(STEPS)]  # fmt: skip


@router.get("/overview", response_class=HTMLResponse)
def overview(request: Request, db: DbSession, user: User) -> HTMLResponse:
    """Dashboard: counts by status, category and severity, what was received, the AI team."""
    by_status = dict(db.execute(select(Incident.status, func.count())
                                .group_by(Incident.status)).all())  # fmt: skip
    cats = db.execute(select(Incident.category, func.count()).where(Incident.category.is_not(None))
                      .group_by(Incident.category).order_by(func.count().desc())).all()  # fmt: skip
    sevs = dict(db.execute(select(Incident.severity, func.count())
                           .where(Incident.severity.is_not(None))
                           .group_by(Incident.severity)).all())  # fmt: skip
    done_verdicts = db.scalars(select(Incident).where(Incident.status == "done")).all()
    n_verified = sum(1 for r in done_verdicts if verified(r))
    avg_ms = db.scalar(select(func.avg(Incident.analysis_ms)).where(Incident.status == "done"))
    recent, _ = list_incidents(db, limit=6)
    detectors = db.scalars(select(ModelVersion).where(ModelVersion.active)
                           .order_by(ModelVersion.name)).all()  # fmt: skip
    busy = by_status.get("pending", 0) + by_status.get("analysing", 0)
    return page(
        "overview.html", nav="overview", csrf=csrf_token(request, user[1]),
        total=sum(by_status.values()), by_status=by_status, categories=cats,
        severities=[(s, sevs.get(s, 0)) for s in ("critical", "high", "medium", "low")],
        n_verified=n_verified, n_done=len(done_verdicts),
        avg_s=round(avg_ms / 1000) if avg_ms else None, recent=recent,
        events=db.scalar(select(func.coalesce(func.sum(IngestBatch.accepted), 0))),
        batches=db.scalar(select(func.count()).select_from(IngestBatch)),
        sources=db.scalar(select(func.count()).select_from(Source)),
        detectors=detectors, team=llm_team(), refresh=REFRESH_SECONDS if busy else None,
    )  # fmt: skip


@router.get("/runbooks", response_class=HTMLResponse)
def runbooks_page(
    request: Request, db: DbSession, user: User, q: Annotated[str, Query(max_length=500)] = ""
) -> HTMLResponse:
    """Search the runbooks by meaning (the same search DETECTIVE uses)."""
    hits, error = None, None
    if q.strip():
        try:
            hits = search_runbooks(request, db, user[0], q.strip(), 5).hits
        except ApiError:
            error = "The embedding model is not reachable right now (is Ollama running?)."
    return page("runbooks.html", nav="runbooks", csrf=csrf_token(request, user[1]), q=q,
                hits=hits, error=error)  # fmt: skip


@router.get("/send", response_class=HTMLResponse)
def send_form(request: Request, user: User) -> HTMLResponse:
    sent = request.query_params.get("sent")
    return page("send.html", nav="send", csrf=csrf_token(request, user[1]), error=None,
                sent=int(sent) if sent and sent.isdigit() else None,
                source=request.query_params.get("source", "browser"), text="",
                max_lines=request.app.state.settings.max_events_per_batch)  # fmt: skip


@router.post("/send")
def send_logs(
    request: Request, db: DbSession, user: User,
    source: Annotated[str, Form(max_length=200)] = "browser",
    lines: Annotated[str, Form(max_length=1_500_000)] = "",
    csrf: Annotated[str, Form()] = "",
):  # type: ignore[no-untyped-def]  # fmt: skip
    """Paste log lines and store them through the same code as POST /v1/ingest (limits, redaction,
    rate limit, queue). Each submission is a new batch."""
    check_csrf(request, user[1], csrf)
    settings = request.app.state.settings
    raw = [ln.rstrip("\r") for ln in lines.split("\n") if ln.strip()]

    def again(msg: str, code: int = 422) -> HTMLResponse:
        return page("send.html", http_status=code, nav="send", csrf=csrf_token(request, user[1]),
                    error=msg, sent=None, source=source, text=lines,
                    max_lines=settings.max_events_per_batch)  # fmt: skip

    if not raw:
        return again("Paste at least one log line.")
    if len(raw) > settings.max_events_per_batch:
        return again(f"That is {len(raw):,} lines; send at most "
                     f"{settings.max_events_per_batch:,} at a time.")  # fmt: skip
    try:
        now = datetime.now(UTC)
        batch = IngestRequest(source=source.strip(), idempotency_key=f"ui-{uuid.uuid4().hex}",
                              events=[EventIn(ts=now, line=ln) for ln in raw])  # fmt: skip
    except ValidationError:
        return again("The source name may use only letters, digits, dot, dash and underscore.")
    try:
        decision = request.app.state.rate_limiter.hit(user[0].id)
    except RateLimiterUnavailable:
        return again("The rate limiter is unavailable; try again in a moment.", 503)
    if not decision.allowed:
        return again(f"Too many requests; wait {decision.retry_after} s and send again.", 429)
    try:
        ack = ingest(batch, request, Response(), db, user[0])
    except ApiError as exc:
        detail_msgs = "; ".join(d.get("msg", "") for d in (exc.details or [])[:3])
        return again(f"Not stored: {exc.detail}" + (f" ({detail_msgs})" if detail_msgs else ""))
    return secure(RedirectResponse(f"/ui/send?sent={ack.accepted}&source={batch.source}",
                                   status_code=303))  # fmt: skip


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

    @app.get("/", include_in_schema=False)
    def _root() -> Response:  # the bare address opens the home page
        return secure(Redirect("/ui", status_code=303))

    @app.exception_handler(LoginRequired)
    async def _to_login(request: Request, exc: LoginRequired):  # type: ignore[no-untyped-def]
        return secure(Redirect("/ui/login", status_code=303))
