from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SHELF_STATES = ("want", "reading", "read")


class Base(DeclarativeBase):
    pass


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    google_sub: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    handle: Mapped[str] = mapped_column(String(60), unique=True)
    search_name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    created_at: Mapped[datetime] = _now()

    @property
    def first_name(self) -> str:
        """What the interface shows for a person: never the surname."""
        parts = self.display_name.split()
        return parts[0] if parts else ""


class UsernameAlias(Base):
    """A username someone used to have: old profile addresses keep redirecting."""

    __tablename__ = "username_aliases"

    handle: Mapped[str] = mapped_column(String(60), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    open_library_id: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    author: Mapped[str | None] = mapped_column(String(500))
    cover_url: Mapped[str | None] = mapped_column(String(500))
    year: Mapped[int | None] = mapped_column(Integer)
    # 'google' or 'openlibrary'; Open Library covers are checked by hand (bookd/cover_review.py).
    cover_source: Mapped[str | None] = mapped_column(String(12))
    cover_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ShelfEntry(Base):
    __tablename__ = "shelf_entries"
    __table_args__ = (
        UniqueConstraint("user_id", "book_id"),
        CheckConstraint("state in ('want', 'reading', 'read')", name="state_known"),
        CheckConstraint("half_stars between 1 and 10", name="half_stars_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"))
    state: Mapped[str] = mapped_column(String(10))
    half_stars: Mapped[int | None] = mapped_column(Integer)
    review: Mapped[str | None] = mapped_column(Text)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id", ondelete="SET NULL"))
    # Brought in by an import: never shown in anyone's feed until the reader changes its state.
    imported: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Imported without a catalog match; waiting in the reader's "Por vincular" inbox.
    pending_link: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    favorite: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    want_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User] = relationship()
    book: Mapped[Book] = relationship()
    # Earlier reads of the same book, newest first. This entry holds the latest read.
    past_reads: Mapped[list["PastRead"]] = relationship(
        order_by="PastRead.read_at.desc()", cascade="all, delete-orphan"
    )

    @property
    def read_count(self) -> int:
        return 1 + len(self.past_reads)


class PastRead(Base):
    __tablename__ = "past_reads"
    __table_args__ = (CheckConstraint("half_stars between 1 and 10", name="past_half_stars_range"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("shelf_entries.id", ondelete="CASCADE"), index=True
    )
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    half_stars: Mapped[int | None] = mapped_column(Integer)
    review: Mapped[str | None] = mapped_column(Text)


class Follow(Base):
    __tablename__ = "follows"
    __table_args__ = (
        UniqueConstraint("follower_id", "followee_id"),
        CheckConstraint("follower_id <> followee_id", name="no_self_follow"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    follower_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    followee_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _now()


class Club(Base):
    __tablename__ = "clubs"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    invite_token: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _now()


class ClubMember(Base):
    __tablename__ = "club_members"
    __table_args__ = (UniqueConstraint("club_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    joined_at: Mapped[datetime] = _now()
    # Set when an admin blocked them: they are not a member and the invite link refuses them.
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()


class ClubBook(Base):
    """A book the club read. Its reading window is open while finished_at is null and it
    is not history (a book loaded by hand after the fact)."""

    __tablename__ = "club_books"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id", ondelete="CASCADE"))
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id"))
    # The admin who designated it; unknown for history books.
    chosen_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    proposed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_history: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    book: Mapped[Book] = relationship()
    chosen_by: Mapped[User | None] = relationship(foreign_keys=[chosen_by_id])
    proposed_by: Mapped[User | None] = relationship(foreign_keys=[proposed_by_id])


class ClubReview(Base):
    """A member's review of one club book: the club's own copy, apart from the shelf."""

    __tablename__ = "club_reviews"
    __table_args__ = (
        UniqueConstraint("club_book_id", "user_id"),
        CheckConstraint("half_stars between 1 and 10", name="club_half_stars_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    club_book_id: Mapped[int] = mapped_column(ForeignKey("club_books.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    half_stars: Mapped[int | None] = mapped_column(Integer)
    review: Mapped[str | None] = mapped_column(Text)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Written after the book's window closed (or for a history book).
    late: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Who saved it; someone other than user_id means an admin entered it for them.
    entered_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    club_book: Mapped[ClubBook] = relationship()
    user: Mapped[User] = relationship(foreign_keys=[user_id])
    entered_by: Mapped[User | None] = relationship(foreign_keys=[entered_by_id])


class ImportJob(Base):
    """A Goodreads import: the parsed rows, plus progress so it can resume after a restart."""

    __tablename__ = "import_jobs"
    __table_args__ = (
        CheckConstraint("status in ('queued', 'running', 'done', 'failed')", name="status_known"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="queued")
    rows: Mapped[list] = mapped_column(JSON)
    total: Mapped[int] = mapped_column(Integer, default=0)
    processed: Mapped[int] = mapped_column(Integer, default=0)
    shelf_read: Mapped[int] = mapped_column(Integer, default=0)
    shelf_reading: Mapped[int] = mapped_column(Integer, default=0)
    shelf_want: Mapped[int] = mapped_column(Integer, default=0)
    matched: Mapped[int] = mapped_column(Integer, default=0)
    pending: Mapped[int] = mapped_column(Integer, default=0)
    existing: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
