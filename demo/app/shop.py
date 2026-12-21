"""Demo target service for the fault-injection benchmark (N0): a tiny "shop" API.

Endpoints (the load generator calls all of them):
  GET  /items            list 20 items           (Postgres, through toxiproxy)
  POST /items            insert one item         (Postgres)
  GET  /cache/{key}      read-through cache      (Redis, falls back to Postgres on a miss)
  GET  /price/{item_id}  price from a dependency (HTTP call to the pricing stub)
  GET  /health           liveness only (no dependency), used by the injectors' health checks
Every 15 s each worker also logs a self-monitoring line (container memory vs limit, CPU
throttling, pool use), and a warning when container memory passes 90% of its limit or when the
container's CPU quota throttled at least half of the scheduler periods.

Logging: one line per event, ``2027-03-08 10:00:00.123 LEVEL component: message``, to stdout and
to a file per process, /logs/app.<pid>.log (bind-mounted). One file per process because several
processes appending to ONE file on a Docker Desktop bind mount overwrite each other's lines (the
N1 hand test found up to 183 damaged lines in 6,000); benchmark/run_all.py merges the files by
timestamp into app.log. Errors are logged with the exception class and the driver's own message,
never swallowed, because those lines are what LogSentinel reads.
Configuration comes only from environment variables (no secrets in code).
"""

from __future__ import annotations

import logging
import os
import random
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import redis
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

DB_HOST = os.environ.get("DB_HOST", "dbproxy")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
DB_NAME = os.environ.get("DB_NAME", "shop")
DB_USER = os.environ.get("DB_USER", "shop")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
PRICING_URL = os.environ.get("PRICING_URL", "http://pricing:8080")
POOL_SIZE = int(os.environ.get("POOL_SIZE", "5"))
MAX_OVERFLOW = int(os.environ.get("MAX_OVERFLOW", "5"))
POOL_TIMEOUT = float(os.environ.get("POOL_TIMEOUT", "3"))
STATEMENT_TIMEOUT_MS = int(os.environ.get("STATEMENT_TIMEOUT_MS", "5000"))
SLOW_MS = int(os.environ.get("SLOW_REQUEST_MS", "1000"))
LOG_FILE = os.environ.get("LOG_FILE", "/logs/app.log")  # written as app.<pid>.log (see above)
CPU_WARN_PCT = 50

FORMAT = "%(asctime)s.%(msecs)03d %(levelname)s %(name)s: %(message)s"
DATEFMT = "%Y-%m-%d %H:%M:%S"


def process_log_file(path: str, pid: int | None = None) -> str:
    """/logs/app.log -> /logs/app.<pid>.log: one writer per file."""
    stem, ext = os.path.splitext(path)
    return f"{stem}.{pid or os.getpid()}{ext}"


def setup_logging() -> None:
    root = logging.getLogger()
    if getattr(root, "_shop_configured", False):
        return
    fmt = logging.Formatter(FORMAT, DATEFMT)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if LOG_FILE:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        handlers.append(logging.FileHandler(process_log_file(LOG_FILE), encoding="utf-8"))
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    root._shop_configured = True  # type: ignore[attr-defined]


setup_logging()
log_http = logging.getLogger("shop.http")
log_db = logging.getLogger("shop.db")
log_cache = logging.getLogger("shop.cache")
log_pricing = logging.getLogger("shop.pricing")
log_app = logging.getLogger("shop.app")

engine = create_engine(
    f"postgresql+psycopg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}",
    pool_size=POOL_SIZE,
    max_overflow=MAX_OVERFLOW,
    pool_timeout=POOL_TIMEOUT,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3, "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}"},
)
cache = redis.Redis(host=REDIS_HOST, port=6379, socket_timeout=2, socket_connect_timeout=2)
pricing = httpx.Client(base_url=PRICING_URL, timeout=2.0)


log_stats = logging.getLogger("shop.stats")
STATS_EVERY_S = int(os.environ.get("STATS_EVERY_S", "15"))


def _cgroup(name: str) -> str | None:
    try:
        return Path("/sys/fs/cgroup", name).read_text().strip()
    except OSError:
        return None


def _cpu_throttled() -> tuple[int, int]:
    stat = dict(line.split() for line in (_cgroup("cpu.stat") or "").splitlines() if " " in line)
    return int(stat.get("nr_periods", 0)), int(stat.get("nr_throttled", 0))


def stats_loop(stop: threading.Event) -> None:
    """Self-monitoring line every STATS_EVERY_S s, as many services log: container memory against
    its limit, the share of CPU periods throttled by the container's CPU quota, and the pool."""
    periods0, throttled0 = _cpu_throttled()
    while not stop.wait(STATS_EVERY_S):
        cur, lim = _cgroup("memory.current"), _cgroup("memory.max")
        mem = int(cur) // 2**20 if cur and cur.isdigit() else -1
        limit = int(lim) // 2**20 if lim and lim.isdigit() else -1
        periods, throttled = _cpu_throttled()
        dp, dt = periods - periods0, throttled - throttled0
        periods0, throttled0 = periods, throttled
        pct = 100.0 * dt / dp if dp else 0.0
        log_stats.info("pid=%d container_mem_mb=%d mem_limit_mb=%d cpu_throttled_pct=%.0f "
                       "pool_checked_out=%d", os.getpid(), mem, limit, pct,
                       engine.pool.checkedout())  # fmt: skip
        if limit > 0 and mem >= 0.9 * limit:
            log_stats.warning("container memory high: %d MB of %d MB limit", mem, limit)
        if pct >= CPU_WARN_PCT:
            log_stats.warning("container CPU throttled in %.0f%% of periods over the last %d s",
                              pct, STATS_EVERY_S)  # fmt: skip


@asynccontextmanager
async def lifespan(app: FastAPI):
    log_app.info(
        "starting shop pid=%d db_host=%s pool_size=%d max_overflow=%d pool_timeout=%.0fs",
        os.getpid(), DB_HOST, POOL_SIZE, MAX_OVERFLOW, POOL_TIMEOUT,
    )  # fmt: skip
    stop = threading.Event()
    threading.Thread(target=stats_loop, args=(stop,), daemon=True).start()
    yield
    stop.set()
    log_app.info("stopping shop pid=%d", os.getpid())


app = FastAPI(lifespan=lifespan)


def _short(exc: BaseException) -> str:
    """Exception class and the first line of the driver message (SQLAlchemy appends a URL)."""
    msg = str(getattr(exc, "orig", None) or exc).strip().splitlines()
    return f"{type(exc).__name__}: {msg[0] if msg else ''}"[:400]


@app.middleware("http")
async def access_log(request: Request, call_next):
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:  # pragma: no cover - handlers below turn errors into responses
        log_http.error("%s %s failed: %s", request.method, request.url.path, _short(exc))
        return JSONResponse({"detail": "internal error"}, status_code=500)
    ms = (time.perf_counter() - t0) * 1000
    if request.url.path != "/health":
        if ms >= SLOW_MS:
            log_http.warning(
                "slow request %s %s status=%d took %.0f ms",
                request.method,
                request.url.path,
                response.status_code,
                ms,
            )
        else:
            log_http.info("%s %s status=%d %.0f ms", request.method, request.url.path,
                          response.status_code, ms)  # fmt: skip
    return response


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/items")
def list_items() -> list[dict]:
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT id, name, price FROM items ORDER BY id DESC LIMIT 20"))
            return [dict(r._mapping) for r in rows]
    except SQLAlchemyError as exc:
        log_db.error("query items failed: %s", _short(exc))
        raise HTTPException(503, "database error") from None


@app.post("/items", status_code=201)
def add_item(item: dict) -> dict:
    name = str(item.get("name", "item"))[:80]
    price = float(item.get("price", 1.0))
    try:
        with engine.begin() as conn:
            new_id = conn.execute(
                text("INSERT INTO items (name, price, note) VALUES (:n, :p, :note) RETURNING id"),
                {"n": name, "p": price, "note": "x" * 400},
            ).scalar_one()
        return {"id": new_id}
    except SQLAlchemyError as exc:
        log_db.error("insert item failed: %s", _short(exc))
        raise HTTPException(503, "database error") from None


@app.get("/cache/{key}")
def cached(key: str) -> dict:
    try:
        val = cache.get(f"item:{key}")
    except redis.RedisError as exc:
        log_cache.error("redis get failed: %s", _short(exc))
        raise HTTPException(503, "cache error") from None
    if val is not None:
        return {"key": key, "value": val.decode(), "hit": True}
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT name FROM items WHERE id = :i"),
                {"i": int(key) if key.isdigit() else 0},
            ).first()
    except SQLAlchemyError as exc:
        log_db.error("cache fill query failed: %s", _short(exc))
        raise HTTPException(503, "database error") from None
    value = row[0] if row else "missing"
    try:
        cache.set(f"item:{key}", value, ex=30)
    except redis.RedisError as exc:
        log_cache.warning("redis set failed: %s", _short(exc))
    return {"key": key, "value": value, "hit": False}


@app.get("/price/{item_id}")
def price(item_id: int) -> dict:
    try:
        r = pricing.get(f"/price/{item_id}")
    except httpx.HTTPError as exc:
        log_pricing.error("pricing request failed: %s", _short(exc))
        raise HTTPException(502, "pricing unavailable") from None
    if r.status_code >= 500:
        log_pricing.error("pricing service returned %d for item %d", r.status_code, item_id)
        raise HTTPException(502, "pricing unavailable")
    data = r.json()
    return {"item_id": item_id, "price": data.get("price", round(random.uniform(1, 99), 2))}
