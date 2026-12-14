"""incident_memory: resolved incidents with user-confirmed causes (L4, optional)

Revision ID: 0008
Revises: 0007

Retrieval reads only rows whose ``confirmed_cause`` is set (partial index), so an unconfirmed
model conclusion can never come back as "memory".
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "incident_memory",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("incident_id", sa.String(20), nullable=False, unique=True),
        sa.Column("summary", sa.String(1000), nullable=False),
        sa.Column("confirmed_cause", sa.String(400), nullable=True),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_incident_memory_confirmed",
        "incident_memory",
        ["created_at"],
        postgresql_where=sa.text("confirmed_cause IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("incident_memory")
