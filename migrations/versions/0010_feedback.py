"""feedback on incident hypotheses (O0/O2)

Revision ID: 0010
Revises: 0009

One row per (incident, hypothesis, API key): a second answer from the same key UPDATES the row
(the latest opinion counts; ``updated_at`` shows it changed). ``hypothesis_id`` is NULL for
feedback on the incident as a whole. ``reviewed_at`` / ``reviewed_label`` are set by the owner's
review (scripts/review_feedback.py); only reviewed rows are ever exported (docs/FEEDBACK.md).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LABELS = "'correct', 'incorrect', 'unsure'"


def upgrade() -> None:
    op.create_table(
        "feedback",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("incident_id", sa.String(20),
                  sa.ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hypothesis_id", sa.String(4), nullable=False, server_default=""),
        sa.Column("label", sa.String(12), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("api_key_id", sa.Integer(), sa.ForeignKey("api_keys.id"), nullable=False),
        sa.Column("reviewed_label", sa.String(12), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(f"label IN ({LABELS})", name="ck_feedback_label"),
        sa.CheckConstraint(f"reviewed_label IS NULL OR reviewed_label IN ({LABELS})",
                           name="ck_feedback_reviewed_label"),
        sa.CheckConstraint("hypothesis_id IN ('', 'H1', 'H2', 'H3')", name="ck_feedback_hyp"),
        sa.UniqueConstraint("incident_id", "hypothesis_id", "api_key_id",
                            name="uq_feedback_incident_hyp_key"),
    )  # fmt: skip
    op.create_index("ix_feedback_reviewed", "feedback", ["reviewed_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_feedback_reviewed", table_name="feedback")
    op.drop_table("feedback")
