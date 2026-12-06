"""worker processing: batch link, template id, processed marker (E0)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06 18:00:00

All new columns are nullable or have a server default, so the migration runs on a table with
rows (existing events simply have no batch and no template yet) and needs no table rewrite.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ingest_batches", sa.Column("processed_at", sa.DateTime(timezone=True)))
    op.add_column(
        "ingest_batches",
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_index(
        "ix_ingest_batches_unprocessed",
        "ingest_batches",
        ["created_at"],
        postgresql_where=sa.text("processed_at IS NULL"),
    )
    op.add_column("log_events", sa.Column("batch_id", sa.Uuid(), nullable=True))
    op.add_column("log_events", sa.Column("template_id", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_log_events_batch_id"), "log_events", ["batch_id"])
    op.create_foreign_key(
        op.f("fk_log_events_batch_id_ingest_batches"),
        "log_events",
        "ingest_batches",
        ["batch_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_log_events_template_id_templates"),
        "log_events",
        "templates",
        ["template_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_log_events_template_id_templates"), "log_events", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("fk_log_events_batch_id_ingest_batches"), "log_events", type_="foreignkey"
    )
    op.drop_index(op.f("ix_log_events_batch_id"), table_name="log_events")
    op.drop_column("log_events", "template_id")
    op.drop_column("log_events", "batch_id")
    op.drop_index(
        "ix_ingest_batches_unprocessed",
        table_name="ingest_batches",
        postgresql_where=sa.text("processed_at IS NULL"),
    )
    op.drop_column("ingest_batches", "attempts")
    op.drop_column("ingest_batches", "processed_at")
