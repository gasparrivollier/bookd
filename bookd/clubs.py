import secrets
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bookd import clock
from bookd.models import Book, Club, ClubBook, ClubMember, ClubReview, User

MAX_NAME = 120

# A blocked row stays in the table, but it is not a membership.
ACTIVE = ClubMember.blocked_at.is_(None)


def create_club(db: Session, admin: User, name: str) -> Club:
    name = name.strip()
    if not name or len(name) > MAX_NAME:
        raise ValueError("club name must be 1 to 120 characters")
    club = Club(name=name, invite_token=secrets.token_urlsafe(16))
    db.add(club)
    db.flush()
    db.add(ClubMember(club_id=club.id, user_id=admin.id, is_admin=True))
    db.flush()
    return club


def is_member(db: Session, user: User, club: Club) -> bool:
    return (
        db.scalar(
            select(ClubMember.id).where(
                ClubMember.club_id == club.id, ClubMember.user_id == user.id, ACTIVE
            )
        )
        is not None
    )


def is_admin(db: Session, user: User, club: Club) -> bool:
    return (
        db.scalar(
            select(ClubMember.id).where(
                ClubMember.club_id == club.id,
                ClubMember.user_id == user.id,
                ClubMember.is_admin.is_(True),
                ACTIVE,
            )
        )
        is not None
    )


def join_club(db: Session, user: User, token: str) -> Club:
    club = db.scalar(select(Club).where(Club.invite_token == token))
    if club is None:
        raise LookupError("unknown invite")
    blocked = db.scalar(
        select(ClubMember.id).where(
            ClubMember.club_id == club.id, ClubMember.user_id == user.id, ~ACTIVE
        )
    )
    if blocked is not None:
        raise LookupError("blocked from this club")
    if not is_member(db, user, club):
        db.add(ClubMember(club_id=club.id, user_id=user.id))
        db.flush()
    return club


def user_clubs(db: Session, user: User) -> list[Club]:
    return list(
        db.scalars(
            select(Club)
            .join(ClubMember, ClubMember.club_id == Club.id)
            .where(ClubMember.user_id == user.id, ACTIVE)
            .order_by(Club.name)
        )
    )


def current_book(db: Session, club: Club) -> ClubBook | None:
    """The book whose reading window is open: designated and not yet replaced."""
    return db.scalar(
        select(ClubBook)
        .where(
            ClubBook.club_id == club.id,
            ClubBook.finished_at.is_(None),
            ClubBook.is_history.is_(False),
        )
        .order_by(ClubBook.started_at.desc(), ClubBook.id.desc())
        .limit(1)
    )


def previous_book(db: Session, club: Club) -> ClubBook | None:
    """The book whose window the current one closed. Books loaded by hand never count."""
    return db.scalar(
        select(ClubBook)
        .where(
            ClubBook.club_id == club.id,
            ClubBook.finished_at.is_not(None),
            ClubBook.is_history.is_(False),
        )
        .order_by(ClubBook.finished_at.desc(), ClubBook.id.desc())
        .limit(1)
    )


def undo_designation(db: Session, acting: User, club: Club, club_book_id: int) -> ClubBook:
    """Drop the open book, with its club reviews, and reopen the one before it.
    `club_book_id` must be the open one, so a repeated tap undoes only once."""
    _require_admin(db, acting, club)
    db.execute(select(Club.id).where(Club.id == club.id).with_for_update())
    current, previous = current_book(db, club), previous_book(db, club)
    if current is None or previous is None or current.id != club_book_id:
        raise ValueError("there is nothing to undo")
    db.delete(current)
    previous.finished_at = None
    db.flush()
    return previous


def past_books(db: Session, club: Club) -> list[ClubBook]:
    return list(
        db.scalars(
            select(ClubBook)
            .where(ClubBook.club_id == club.id, ClubBook.finished_at.is_not(None))
            .order_by(ClubBook.finished_at.desc(), ClubBook.id.desc())
        )
    )


def club_books(db: Session, club: Club) -> list[ClubBook]:
    """Every book of the club, the latest first (open one, then closed and history by date)."""
    when = func.coalesce(ClubBook.finished_at, ClubBook.started_at)
    return list(
        db.scalars(
            select(ClubBook)
            .where(ClubBook.club_id == club.id)
            .order_by(ClubBook.finished_at.is_(None).desc(), when.desc(), ClubBook.id.desc())
        )
    )


def club_members(db: Session, club: Club) -> list[ClubMember]:
    """Admins first, then in order of joining."""
    return list(
        db.scalars(
            select(ClubMember)
            .where(ClubMember.club_id == club.id, ACTIVE)
            .order_by(ClubMember.is_admin.desc(), ClubMember.joined_at, ClubMember.id)
        )
    )


def _membership(db: Session, user: User, club: Club) -> ClubMember | None:
    return db.scalar(
        select(ClubMember).where(
            ClubMember.club_id == club.id, ClubMember.user_id == user.id, ACTIVE
        )
    )


def _admin_count(db: Session, club: Club) -> int:
    return db.scalar(
        select(func.count())
        .select_from(ClubMember)
        .where(ClubMember.club_id == club.id, ClubMember.is_admin.is_(True), ACTIVE)
    )


def _require_admin(db: Session, acting: User, club: Club) -> None:
    if not is_admin(db, acting, club):
        raise PermissionError("only a club admin can do this")


def set_admin(db: Session, acting: User, club: Club, target: User, value: bool) -> None:
    _require_admin(db, acting, club)
    member = _membership(db, target, club)
    if member is None:
        raise ValueError("that person is not in the club")
    if member.is_admin == value:
        return
    if not value and _admin_count(db, club) <= 1:
        raise ValueError("the club needs at least one admin")
    member.is_admin = value
    db.flush()


def remove_member(db: Session, acting: User, club: Club, target: User) -> None:
    """Take someone out of the club. Their club reviews stay (they are part of its history)."""
    _require_admin(db, acting, club)
    member = _membership(db, target, club)
    if member is None:
        raise ValueError("that person is not in the club")
    if member.is_admin and _admin_count(db, club) <= 1:
        raise ValueError("the last admin cannot be removed")
    db.delete(member)
    db.flush()


def block_member(db: Session, acting: User, club: Club, target: User) -> None:
    """Take someone out and keep them out: the invite link refuses them from now on."""
    _require_admin(db, acting, club)
    member = _membership(db, target, club)
    if member is None:
        raise ValueError("that person is not in the club")
    if member.is_admin and _admin_count(db, club) <= 1:
        raise ValueError("the last admin cannot be removed")
    member.is_admin = False
    member.blocked_at = datetime.now(UTC)
    db.flush()


def leave_club(db: Session, user: User, club: Club) -> bool:
    """Leave the club. True when it was the only member, so the whole club was deleted."""
    member = _membership(db, user, club)
    if member is None:
        raise ValueError("you are not in this club")
    remaining = db.scalar(
        select(func.count()).select_from(ClubMember).where(ClubMember.club_id == club.id, ACTIVE)
    )
    if remaining == 1:
        db.delete(club)  # books and reviews go with it (ON DELETE CASCADE)
        db.flush()
        return True
    if member.is_admin and _admin_count(db, club) <= 1:
        raise ValueError("name another admin before leaving")
    db.delete(member)
    db.flush()
    return False


def _require_member(db: Session, user: User | None, club: Club) -> None:
    if user is not None and not is_member(db, user, club):
        raise ValueError("that person is not in the club")


def designate_book(
    db: Session, acting: User, club: Club, book: Book, proposed_by: User | None = None
) -> ClubBook:
    """Open the reading window of `book`, closing the one that was open."""
    _require_admin(db, acting, club)
    _require_member(db, proposed_by, club)
    current = current_book(db, club)
    if current is not None:
        if current.book_id == book.id:
            current.proposed_by_id = proposed_by.id if proposed_by else None
            db.flush()
            return current
        previous = previous_book(db, club)
        if previous is not None and previous.book_id == book.id:
            reopened = undo_designation(db, acting, club, current.id)
            if proposed_by is not None:
                reopened.proposed_by_id = proposed_by.id
                db.flush()
            return reopened
        current.finished_at = datetime.now(UTC)
    chosen = ClubBook(
        club_id=club.id,
        book_id=book.id,
        chosen_by_id=acting.id,
        proposed_by_id=proposed_by.id if proposed_by else None,
    )
    db.add(chosen)
    db.flush()
    return chosen


def remove_club_book(db: Session, acting: User, club: Club, club_book: ClubBook) -> None:
    """Drop any book of the club (open, closed or loaded by hand) with its club reviews.
    Personal reviews stay, and no earlier window reopens: that is what "undo" is for."""
    _require_admin(db, acting, club)
    if club_book.club_id != club.id:
        raise ValueError("that book is not from this club")
    db.delete(club_book)
    db.flush()


def add_history_book(
    db: Session,
    acting: User,
    club: Club,
    book: Book,
    proposed_by: User | None,
    month: int,
    year: int,
    scores: dict[int, int | None],
) -> ClubBook:
    """Load a book the club already read: approximate date (day 15) and, optionally, each
    member's score in half stars. Those reviews are entered by the admin on their behalf."""
    _require_admin(db, acting, club)
    _require_member(db, proposed_by, club)
    now = clock.local_now()
    if not 1 <= month <= 12 or not 1900 <= year or (year, month) > (now.year, now.month):
        raise ValueError("that month and year are not valid")
    for user_id, half_stars in scores.items():
        if half_stars is None:
            continue
        member = db.get(User, user_id)
        if member is None or not is_member(db, member, club):
            raise ValueError("scores can only be given for members")
        if not 1 <= half_stars <= 10:
            raise ValueError("a score goes from half a star to five")
    when = datetime(year, month, 15, 12, 0, tzinfo=UTC)
    # Reading a book again is fine; the same book twice in the same month is a double load.
    if db.scalar(
        select(ClubBook.id).where(
            ClubBook.club_id == club.id,
            ClubBook.book_id == book.id,
            ClubBook.is_history.is_(True),
            ClubBook.started_at == when,
        )
    ):
        raise ValueError("that book is already loaded for that month")
    entry = ClubBook(
        club_id=club.id,
        book_id=book.id,
        chosen_by_id=None,
        proposed_by_id=proposed_by.id if proposed_by else None,
        is_history=True,
        started_at=when,
        finished_at=when,
    )
    db.add(entry)
    db.flush()
    for user_id, half_stars in scores.items():
        if half_stars is not None:
            db.add(
                ClubReview(
                    club_book_id=entry.id,
                    user_id=user_id,
                    half_stars=half_stars,
                    read_at=when,
                    late=True,
                    entered_by_id=acting.id,
                )
            )
    db.flush()
    return entry
