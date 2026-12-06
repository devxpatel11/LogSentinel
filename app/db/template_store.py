"""Postgres TemplateStore (D3): templates and parser snapshots survive restarts."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ParserState, Template


class PostgresTemplateStore:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def load_templates(self, parser: str) -> dict[int, tuple[int, str]]:
        with self.sessions() as db:
            rows = db.execute(
                select(Template.cluster_id, Template.id, Template.text).where(
                    Template.parser == parser
                )
            )
            return {cid: (tid, text) for cid, tid, text in rows}

    def upsert_template(self, parser: str, cluster_id: int, text: str) -> int:
        stmt = pg_insert(Template).values(parser=parser, cluster_id=cluster_id, text=text)
        stmt = stmt.on_conflict_do_update(
            index_elements=["parser", "cluster_id"],
            set_={"text": stmt.excluded.text, "updated_at": func.now()},
        ).returning(Template.id)
        with self.sessions() as db:
            template_id = db.execute(stmt).scalar_one()
            db.commit()
            return int(template_id)

    def load_state(self, parser: str) -> bytes | None:
        with self.sessions() as db:
            return db.scalar(select(ParserState.state).where(ParserState.parser == parser))

    def save_state(self, parser: str, state: bytes) -> None:
        stmt = pg_insert(ParserState).values(parser=parser, state=state)
        stmt = stmt.on_conflict_do_update(
            index_elements=["parser"], set_={"state": stmt.excluded.state, "updated_at": func.now()}
        )
        with self.sessions() as db:
            db.execute(stmt)
            db.commit()
