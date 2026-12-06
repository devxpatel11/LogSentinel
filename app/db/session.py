"""Engine and session factory. One engine per process; one session per request."""

from __future__ import annotations

import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping: drop dead connections (e.g. after a Postgres restart) instead of erroring.
    # connect_timeout: fail fast instead of hanging when the database host is unreachable.
    return create_engine(
        get_settings().database_url, pool_pre_ping=True, connect_args={"connect_timeout": 5}
    )


def _forget_pool_after_fork() -> None:
    """In a forked child (the RQ work horse), never reuse the parent's pooled connections.

    A forked process inherits the parent's open sockets; two processes talking over one Postgres
    connection corrupt each other's protocol state (seen in E3 as "prepared statement _pg3_0
    already exists"). close=False leaves the parent's connections alone and gives the child a
    fresh, empty pool. See SQLAlchemy docs: "Using Connection Pools with Multiprocessing or
    os.fork()".
    """
    if get_engine.cache_info().currsize:
        get_engine().dispose(close=False)


if hasattr(os, "register_at_fork"):  # POSIX only; Windows has no fork
    os.register_at_fork(after_in_child=_forget_pool_after_fork)


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: a session that is always closed after the request."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
