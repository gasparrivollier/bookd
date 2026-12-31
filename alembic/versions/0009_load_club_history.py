"""load one club's history from a private JSON file, if present

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-31 12:00:01

The file (CLUB_HISTORY_FILE, by default /private/club-history.json) is copied to the server
by hand before deploying and deleted once the load is checked. It never lives in the
repository. Without the file (development, tests, other installs) this does nothing.
Running it again adds nothing (see bookd.club_history_load).
"""

import json
import logging
import os
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy.orm import Session

from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    path = Path(os.environ.get("CLUB_HISTORY_FILE", "/private/club-history.json"))
    if not path.is_file():
        log.info("0009: no club history file, nothing to load")
        return

    # Imported here so later changes to the app code never break loading this module.
    from bookd.club_history_load import load_club_history

    data = json.loads(path.read_text(encoding="utf-8"))
    session = Session(bind=op.get_bind())
    report = load_club_history(session, data)
    session.flush()
    if not report.club_found:
        print("0009: club not found: nothing was loaded")
        return
    # Counts only: names and scores stay out of the logs.
    print(
        f"0009: club history loaded: {report.created_books} books,"
        f" {report.created_reviews} club reviews, {report.created_entries} shelf entries,"
        f" {len(report.skipped)} skipped"
    )


def downgrade() -> None:
    # Data only: the loaded rows look like any other and are left in place.
    pass
