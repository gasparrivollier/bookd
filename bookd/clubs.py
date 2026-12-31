import secrets
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from bookd.models import Book, Club, ClubBook, ClubMember, ShelfEntry, User
from bookd.shelf import set_review, set_state

MAX_NAME = 120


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
                ClubMember.club_id == club.id, ClubMember.user_id == user.id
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
            )
        )
        is not None
    )


def join_club(db: Session, user: User, token: str) -> Club:
    club = db.scalar(select(Club).where(Club.invite_token == token))
    if club is None:
        raise LookupError("unknown invite")
    if not is_member(db, user, club):
        db.add(ClubMember(club_id=club.id, user_id=user.id))
        db.flush()
    return club


def user_clubs(db: Session, user: User) -> list[Club]:
    return list(
        db.scalars(
            select(Club)
            .join(ClubMember, ClubMember.club_id == Club.id)
            .where(ClubMember.user_id == user.id)
            .order_by(Club.name)
        )
    )


def current_book(db: Session, club: Club) -> ClubBook | None:
    return db.scalar(
        select(ClubBook)
        .where(ClubBook.club_id == club.id, ClubBook.finished_at.is_(None))
        .order_by(ClubBook.started_at.desc(), ClubBook.id.desc())
        .limit(1)
    )


def past_books(db: Session, club: Club) -> list[ClubBook]:
    return list(
        db.scalars(
            select(ClubBook)
            .where(ClubBook.club_id == club.id, ClubBook.finished_at.is_not(None))
            .order_by(ClubBook.finished_at.desc(), ClubBook.id.desc())
        )
    )


def set_current_book(db: Session, acting_user: User, club: Club, book: Book) -> ClubBook:
    if not is_admin(db, acting_user, club):
        raise PermissionError("only the club admin can choose the book")
    current = current_book(db, club)
    if current is not None:
        if current.book_id == book.id:
            return current
        current.finished_at = datetime.now(UTC)
    chosen = ClubBook(club_id=club.id, book_id=book.id, chosen_by_id=acting_user.id)
    db.add(chosen)
    db.flush()
    return chosen


def _reviews_query(club: Club, current: ClubBook):
    return (
        select(ShelfEntry)
        .join(
            ClubMember, (ClubMember.user_id == ShelfEntry.user_id) & (ClubMember.club_id == club.id)
        )
        .where(
            ShelfEntry.club_id == club.id,
            ShelfEntry.book_id == current.book_id,
            or_(ShelfEntry.review.is_not(None), ShelfEntry.half_stars.is_not(None)),
        )
    )


def club_reviews(db: Session, club: Club) -> list[ShelfEntry]:
    current = current_book(db, club)
    if current is None:
        return []
    return list(db.scalars(_reviews_query(club, current).order_by(ShelfEntry.updated_at.desc())))


def review_progress(db: Session, club: Club) -> tuple[int, int]:
    """(members who reviewed the current book, members)."""
    total = db.scalar(
        select(func.count()).select_from(ClubMember).where(ClubMember.club_id == club.id)
    )
    current = current_book(db, club)
    if current is None:
        return 0, total
    return len(club_reviews(db, club)), total


def club_review(
    db: Session,
    user: User,
    club: Club,
    half_stars: int | None,
    text: str | None,
    *,
    favorite: bool | None = None,
    reread: bool = False,
    finished_on: date | None = None,
) -> ShelfEntry:
    if not is_member(db, user, club):
        raise PermissionError("only members can review for the club")
    current = current_book(db, club)
    if current is None:
        raise ValueError("the club has no current book")
    set_state(db, user, current.book, "read")
    return set_review(
        db,
        user,
        current.book,
        half_stars,
        text,
        club_id=club.id,
        reread=reread,
        finished_on=finished_on,
        favorite=favorite,
    )
