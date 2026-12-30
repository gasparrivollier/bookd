"""usernames: first-name handles and redirects from the old ones

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-30 18:00:00

"""

import re
import secrets
import unicodedata
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().strip()


def _base(display_name: str) -> str:
    parts = display_name.split()
    base = re.sub(r"[^a-z0-9]", "", _fold(parts[0] if parts else ""))[:14]
    return base if len(base) >= 3 else "lector"


def upgrade() -> None:
    op.create_table(
        "username_aliases",
        sa.Column("handle", sa.String(60), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
    )
    op.create_index("ix_username_aliases_user_id", "username_aliases", ["user_id"])
    bind = op.get_bind()
    users = bind.execute(
        sa.text("select id, display_name, handle from users order by id")
    ).fetchall()
    taken = {row.handle for row in users}
    for row in users:
        base = _base(row.display_name)
        if row.handle == base:
            continue
        # Earlier people keep their handle when it is already first-name only.
        candidate = base
        while candidate in taken:
            candidate = f"{base}{secrets.randbelow(9000) + 1000}"
        taken.add(candidate)
        bind.execute(
            sa.text("insert into username_aliases (handle, user_id) values (:h, :u)"),
            {"h": row.handle, "u": row.id},
        )
        bind.execute(
            sa.text("update users set handle = :h, search_name = :s where id = :u"),
            {"h": candidate, "s": _fold(f"{row.display_name} {candidate}"), "u": row.id},
        )


def downgrade() -> None:
    op.drop_index("ix_username_aliases_user_id", table_name="username_aliases")
    op.drop_table("username_aliases")
