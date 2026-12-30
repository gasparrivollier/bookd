"""when a book was added to the shelf

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-30 18:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "shelf_entries",
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    # Best guess for rows that predate the column: when it entered the shelf.
    op.execute("UPDATE shelf_entries SET added_at = COALESCE(want_at, read_at, updated_at)")


def downgrade() -> None:
    op.drop_column("shelf_entries", "added_at")
