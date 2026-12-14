"""incidents, incident_events and llm_calls.incident_id (M2 orchestrator)

Revision ID: 0009
Revises: 0008

``incidents`` stores the bundle and every agent output as JSONB (validated by app/schemas.py before
writing); ``incident_events`` is the ordered transition trace (unique (incident_id, seq)), so a
run can be replayed; ``llm_calls.incident_id`` links each model call to its incident.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(20), primary_key=True),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("llm_status", sa.String(20), nullable=True),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("n_sessions", sa.Integer(), nullable=False),
        sa.Column("max_score", sa.Float(), nullable=False),
        sa.Column("category", sa.String(40), nullable=True),
        sa.Column("severity", sa.String(20), nullable=True),
        sa.Column("title", sa.String(160), nullable=True),
        sa.Column("bundle", JSONB(), nullable=False),
        sa.Column("scout", JSONB(), nullable=True),
        sa.Column("hypotheses", JSONB(), nullable=True),
        sa.Column("verdicts", JSONB(), nullable=True),
        sa.Column("runbook_ids", JSONB(), nullable=True),
        sa.Column("report_md", sa.Text(), nullable=True),
        sa.Column("report_source", sa.String(20), nullable=True),
        sa.Column("fallback_summary", sa.Text(), nullable=True),
        sa.Column("analysis_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    )
    op.create_index("ix_incidents_created", "incidents", ["created_at", "id"])
    op.create_table(
        "incident_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "incident_id",
            sa.String(20),
            sa.ForeignKey("incidents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("from_state", sa.String(20), nullable=True),
        sa.Column("to_state", sa.String(20), nullable=False),
        sa.Column("detail", JSONB(), server_default="{}", nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("incident_id", "seq"),
    )
    op.add_column("llm_calls", sa.Column("incident_id", sa.String(20), nullable=True))
    op.create_index("ix_llm_calls_incident_id", "llm_calls", ["incident_id"])


def downgrade() -> None:
    op.drop_index("ix_llm_calls_incident_id", table_name="llm_calls")
    op.drop_column("llm_calls", "incident_id")
    op.drop_table("incident_events")
    op.drop_table("incidents")
