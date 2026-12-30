"""past reads

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-29 23:40:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "past_reads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entry_id", sa.Integer(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("half_stars", sa.Integer(), nullable=True),
        sa.Column("review", sa.Text(), nullable=True),
        sa.CheckConstraint("half_stars between 1 and 10", name="past_half_stars_range"),
        sa.ForeignKeyConstraint(["entry_id"], ["shelf_entries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_past_reads_entry_id", "past_reads", ["entry_id"])


def downgrade() -> None:
    op.drop_index("ix_past_reads_entry_id", table_name="past_reads")
    op.drop_table("past_reads")
