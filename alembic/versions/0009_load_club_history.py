"""one-off load of one club's history (already done in production; now does nothing)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-31 12:00:01

This used to read a private JSON file (CLUB_HISTORY_FILE) and load a club's past books with
bookd.club_history_load. It ran once in production and the file was deleted. It imported the
live ORM models, so any later column added to those tables would have broken it on a new
database; it is now a no-op. The loader stays in bookd/club_history_load.py with its tests.
"""

from collections.abc import Sequence

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
