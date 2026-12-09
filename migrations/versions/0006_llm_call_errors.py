"""llm_calls: attempts and error type per call (J2)

Revision ID: 0006
Revises: 0005

One row per ``app.llm.client.call``: ``attempts`` counts transport retries (1 = first try
worked), ``error`` is the exception type of a failed call (NULL when ok). Additive and nullable
or defaulted, so existing rows stay valid.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "llm_calls", sa.Column("attempts", sa.Integer(), server_default="1", nullable=False)
    )
    op.add_column("llm_calls", sa.Column("error", sa.String(length=60), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_calls", "error")
    op.drop_column("llm_calls", "attempts")
