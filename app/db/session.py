"""Engine and session factory. One engine per process; one session per request."""

from __future__ import annotations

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
