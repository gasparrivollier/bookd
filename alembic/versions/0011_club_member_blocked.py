"""clubs: an admin can block a member from coming back

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-31 13:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("club_members", sa.Column("blocked_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    # Without the column a blocked person would count as a member again.
    op.execute("delete from club_members where blocked_at is not null")
    op.drop_column("club_members", "blocked_at")
