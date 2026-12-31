"""cover review: remember where a cover came from and whether somebody checked it

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-31 12:00:02

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("books", sa.Column("cover_source", sa.String(length=12), nullable=True))
    op.add_column(
        "books", sa.Column("cover_reviewed_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Every cover already saved: Open Library ones start out pending review.
    op.execute(
        "update books set cover_source = case"
        " when cover_url like 'https://covers.openlibrary.org/%' then 'openlibrary'"
        " else 'google' end where cover_url is not null and cover_url <> ''"
    )


def downgrade() -> None:
    op.drop_column("books", "cover_reviewed_at")
    op.drop_column("books", "cover_source")
