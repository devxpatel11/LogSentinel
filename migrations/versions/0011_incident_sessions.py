"""sessions that belong to an incident (live incident detection)

Revision ID: 0011
Revises: 0010

One row per session key that live detection (app/incidents/live.py) put into an incident. The
primary key on ``session_key`` means a session joins at most one incident, so a flagged session
is never turned into a second incident by a later detection pass.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "incident_sessions",
        sa.Column("session_key", sa.String(64), primary_key=True),
        sa.Column("incident_id", sa.String(20),
                  sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )  # fmt: skip
    op.create_index("ix_incident_sessions_incident", "incident_sessions", ["incident_id"])


def downgrade() -> None:
    op.drop_index("ix_incident_sessions_incident", table_name="incident_sessions")
    op.drop_table("incident_sessions")
