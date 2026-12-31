"""clubs rework: several admins, book history and club reviews

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-31 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Admins: a flag on the membership instead of a single clubs.admin_id.
    op.add_column(
        "club_members",
        sa.Column("is_admin", sa.Boolean(), server_default="false", nullable=False),
    )
    op.execute(
        "insert into club_members (club_id, user_id, is_admin)"
        " select id, admin_id, true from clubs"
        " on conflict (club_id, user_id) do update set is_admin = true"
    )
    op.drop_column("clubs", "admin_id")

    # Club books: who proposed it, books loaded by hand, designer unknown for those.
    op.alter_column("club_books", "chosen_by_id", existing_type=sa.Integer(), nullable=True)
    op.add_column(
        "club_books",
        sa.Column(
            "proposed_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "club_books",
        sa.Column("is_history", sa.Boolean(), server_default="false", nullable=False),
    )

    op.create_table(
        "club_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "club_book_id",
            sa.Integer(),
            sa.ForeignKey("club_books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("half_stars", sa.Integer(), nullable=True),
        sa.Column("review", sa.Text(), nullable=True),
        sa.Column("favorite", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("late", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "entered_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("club_book_id", "user_id"),
        sa.CheckConstraint("half_stars between 1 and 10", name="club_half_stars_range"),
    )
    op.create_index("ix_club_reviews_user_id", "club_reviews", ["user_id"])

    # Backfill: each shelf entry written for a club becomes a review of that club's book.
    # If the club read the book more than once, it belongs to the latest window that had
    # started when the review was last saved (or the latest window at all). Former members
    # keep their reviews. Entries whose book the club never had are left out (they stay in
    # shelf_entries, whose club_id is kept untouched).
    op.execute(
        """
        insert into club_reviews (club_book_id, user_id, half_stars, review, favorite, read_at,
                                  late, entered_by_id, created_at, updated_at)
        select cb.id, se.user_id, se.half_stars, se.review, se.favorite, se.read_at,
               false, se.user_id, se.added_at, se.updated_at
        from shelf_entries se
        join lateral (
            select c.id from club_books c
            where c.club_id = se.club_id and c.book_id = se.book_id
            order by (c.started_at <= se.updated_at) desc, c.started_at desc, c.id desc
            limit 1
        ) cb on true
        where se.club_id is not null
          and (se.half_stars is not null or se.review is not null)
        on conflict (club_book_id, user_id) do nothing
        """
    )


def downgrade() -> None:
    # Loses data that 0007 cannot hold: late reviews and reviews entered by an admin (the
    # personal ones still live in shelf_entries), who proposed each book, the extra admins,
    # clubs left without members (deleted, as 0007 needs an admin for every club), and the
    # club link of reviews written after 0008 (shelf_entries.club_id is no longer updated).
    op.add_column("clubs", sa.Column("admin_id", sa.Integer(), nullable=True))
    op.execute(
        """
        update clubs set admin_id = (
            select m.user_id from club_members m
            where m.club_id = clubs.id
            order by m.is_admin desc, m.joined_at, m.id
            limit 1
        )
        """
    )
    op.execute("delete from clubs where admin_id is null")
    op.alter_column("clubs", "admin_id", existing_type=sa.Integer(), nullable=False)
    op.create_foreign_key("clubs_admin_id_fkey", "clubs", "users", ["admin_id"], ["id"])

    op.drop_index("ix_club_reviews_user_id", table_name="club_reviews")
    op.drop_table("club_reviews")

    # Books loaded by hand have no designer: 0007 needs one, so the club admin takes it.
    op.execute(
        "update club_books set chosen_by_id = clubs.admin_id from clubs"
        " where clubs.id = club_books.club_id and club_books.chosen_by_id is null"
    )
    op.drop_column("club_books", "is_history")
    op.drop_column("club_books", "proposed_by_id")
    op.alter_column("club_books", "chosen_by_id", existing_type=sa.Integer(), nullable=False)
    op.drop_column("club_members", "is_admin")
