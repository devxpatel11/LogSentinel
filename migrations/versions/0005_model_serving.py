"""model serving: model_versions, session_events, anomaly_scores (I2)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-08 10:00:00

* model_versions: one row per saved model artefact; at most ONE active version per model name
  (partial unique index), so "which version scores right now" is a single row lookup.
* session_events: which events belong to which session (an HDFS line can name several blocks, and
  offline every one of them gets the event, so this is many-to-many).
* anomaly_scores: the latest score of a session under one model version (upserted when a later
  batch adds events to the session).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("path", sa.String(300), nullable=False),
        sa.Column("artefact_sha256", sa.String(64), nullable=False),
        sa.Column("data_hash", sa.String(64), nullable=False),
        sa.Column("metrics_json", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("name", "version", name="uq_model_versions_name_version"),
    )
    op.create_index(
        "ux_model_versions_one_active",
        "model_versions",
        ["name"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.create_table(
        "session_events",
        sa.Column("session_key", sa.String(64), nullable=False),
        sa.Column(
            "event_id",
            sa.BigInteger(),
            sa.ForeignKey("log_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("session_key", "event_id", name="pk_session_events"),
    )
    op.create_index("ix_session_events_event_id", "session_events", ["event_id"])
    op.create_table(
        "anomaly_scores",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("session_key", sa.String(64), nullable=False),
        sa.Column(
            "model_version_id",
            sa.Integer(),
            sa.ForeignKey("model_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("decision", sa.Boolean(), nullable=False),
        sa.Column("n_events", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column(
            "scored_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "session_key", "model_version_id", name="uq_anomaly_scores_session_version"
        ),
    )
    op.create_index(
        "ix_anomaly_scores_flagged",
        "anomaly_scores",
        ["model_version_id", "scored_at"],
        postgresql_where=sa.text("decision"),
    )


def downgrade() -> None:
    op.drop_index("ix_anomaly_scores_flagged", table_name="anomaly_scores")
    op.drop_table("anomaly_scores")
    op.drop_index("ix_session_events_event_id", table_name="session_events")
    op.drop_table("session_events")
    op.drop_index("ux_model_versions_one_active", table_name="model_versions")
    op.drop_table("model_versions")
