"""B2/B4: models, constraints and migrations against a real Postgres."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import ApiKey, LogEvent, Source
from tests.conftest import alembic_config, derived_db_url

CORE_TABLES = {"api_keys", "sources", "log_events", "templates", "llm_calls"}


def make_source(session: Session) -> Source:
    key = ApiKey(name="test", key_hash="0" * 64)
    source = Source(name="hdfs", api_key=key)
    session.add_all([key, source])
    session.flush()
    return source


def test_insert_key_source_event_counts(db_session: Session) -> None:
    source = make_source(db_session)
    db_session.add(
        LogEvent(
            source_id=source.id,
            ts=datetime(2026, 12, 6, tzinfo=UTC),
            raw_line="081109 203615 148 INFO dfs.DataNode: hello",
            idempotency_key="batch-1:0",
        )
    )
    db_session.flush()
    assert db_session.scalar(select(func.count()).select_from(ApiKey)) == 1
    assert db_session.scalar(select(func.count()).select_from(Source)) == 1
    assert db_session.scalar(select(func.count()).select_from(LogEvent)) == 1


def test_rollback_isolates_tests(db_session: Session) -> None:
    """Runs after the insert test: its rows must be gone."""
    assert db_session.scalar(select(func.count()).select_from(LogEvent)) == 0


def test_duplicate_idempotency_key_rejected(db_session: Session) -> None:
    source = make_source(db_session)
    ts = datetime(2026, 12, 6, tzinfo=UTC)
    db_session.add(LogEvent(source_id=source.id, ts=ts, raw_line="a", idempotency_key="k:0"))
    db_session.flush()
    db_session.add(LogEvent(source_id=source.id, ts=ts, raw_line="b", idempotency_key="k:0"))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_timestamps_are_timezone_aware(db_session: Session) -> None:
    source = make_source(db_session)
    ev = LogEvent(
        source_id=source.id, ts=datetime(2026, 1, 1, tzinfo=UTC), raw_line="x", idempotency_key="t"
    )
    db_session.add(ev)
    db_session.flush()
    db_session.refresh(ev)
    assert ev.ts.tzinfo is not None and ev.received_at.tzinfo is not None


def test_migration_applied_and_at_head(engine: Engine, test_db_url: str) -> None:
    tables = set(inspect(engine).get_table_names())
    assert CORE_TABLES <= tables
    head = ScriptDirectory.from_config(alembic_config(test_db_url)).get_current_head()
    with engine.connect() as conn:
        current = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert current == head
    index_names = {ix["name"] for ix in inspect(engine).get_indexes("log_events")}
    assert "ix_log_events_ts" in index_names


def test_migrations_up_down_up() -> None:
    """upgrade head -> downgrade base -> upgrade head on an empty, separate database."""
    url = derived_db_url("migr")
    cfg = alembic_config(url)
    eng = create_engine(url)
    try:
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        assert CORE_TABLES <= set(inspect(eng).get_table_names())
        command.downgrade(cfg, "base")
        assert not (CORE_TABLES & set(inspect(eng).get_table_names()))
        command.upgrade(cfg, "head")
        assert CORE_TABLES <= set(inspect(eng).get_table_names())
    finally:
        eng.dispose()


def test_engine_pool_is_reset_in_forked_child() -> None:
    """E3 regression: a forked RQ work horse must not share the parent's DB connections."""
    import os

    import pytest

    if not hasattr(os, "fork"):
        pytest.skip("fork is POSIX-only (runs in CI on Linux)")
    from app.db import session as s

    engine = s.get_engine()
    pool_before = engine.pool
    read, write = os.pipe()
    pid = os.fork()
    if pid == 0:  # child: the after-fork hook must have replaced the pool
        os.write(write, b"1" if engine.pool is not pool_before else b"0")
        os._exit(0)
    os.waitpid(pid, 0)
    assert os.read(read, 1) == b"1"
    assert engine.pool is pool_before  # the parent keeps its pool
