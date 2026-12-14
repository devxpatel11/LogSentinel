"""runbook_chunks with a pgvector column and an HNSW cosine index (L1)

Revision ID: 0007
Revises: 0006

``vector(768)``: nomic-embed-text's dimension (Ollama model page). The HNSW index uses the cosine
operator class ``vector_cosine_ops`` (pgvector README), matching the ``<=>`` operator in
app/rag/store.py; an index built for another operator would never be used by those queries.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "runbook_chunks",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("component", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(300), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),  # fmt: skip
    )
    op.execute(
        "CREATE INDEX ix_runbook_chunks_embedding_hnsw ON runbook_chunks "
        "USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    # drops its index too; the extension stays (other tables may use it)
    op.drop_table("runbook_chunks")
