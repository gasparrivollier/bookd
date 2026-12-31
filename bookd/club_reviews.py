"""A club's own reviews of its books (rules 3 to 6 of the clubs design).

While a book's window is open, the club copy follows the personal review: saving in the
club saves the personal one, and saving the personal one updates every club that has the
book open. Once the window closes the copy stays as it was. A late review (a closed or
history book) lives only in the club and never touches the shelf."""

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from bookd.clubs import current_book, is_member, user_clubs
from bookd.models import Book, Club, ClubBook, ClubMember, ClubReview, ShelfEntry, User
from bookd.shelf import finish_datetime, set_review, set_state, validate_review

_HAS_CONTENT = or_(ClubReview.half_stars.is_not(None), ClubReview.review.is_not(None))


class EmptyReview(ValueError):
    """A late review with neither score nor text."""


def _is_open(db: Session, club: Club, club_book: ClubBook) -> bool:
    current = current_book(db, club)
    return current is not None and current.id == club_book.id


def _find(db: Session, user: User, club_book: ClubBook) -> ClubReview | None:
    return db.scalar(
        select(ClubReview).where(
            ClubReview.club_book_id == club_book.id, ClubReview.user_id == user.id
        )
    )


def _copy_entry(db: Session, user: User, club_book: ClubBook, entry: ShelfEntry) -> None:
    """Make the open-window club copy match the personal entry; no score nor text: no copy."""
    review = _find(db, user, club_book)
    if entry.half_stars is None and entry.review is None:
        if review is not None:
            db.delete(review)
        return
    if review is None:
        review = ClubReview(club_book_id=club_book.id, user_id=user.id)
        db.add(review)
    review.half_stars = entry.half_stars
    review.review = entry.review
    review.favorite = entry.favorite
    review.read_at = entry.read_at
    review.late = False
    review.entered_by_id = user.id


def mirror_personal_review(db: Session, user: User, book: Book) -> int:
    """Copy the user's personal review of `book` to every club of theirs whose open book it
    is. Closed windows and history books are never touched. Returns how many clubs."""
    entry = db.scalar(
        select(ShelfEntry).where(ShelfEntry.user_id == user.id, ShelfEntry.book_id == book.id)
    )
    if entry is None or entry.state != "read":
        return 0
    touched = 0
    for club in user_clubs(db, user):
        current = current_book(db, club)
        if current is not None and current.book_id == book.id:
            _copy_entry(db, user, current, entry)
            touched += 1
    db.flush()
    return touched


def save_club_review(
    db: Session,
    user: User,
    club: Club,
    club_book: ClubBook,
    half_stars: int | None,
    text: str | None,
    *,
    favorite: bool = False,
    finished_on: date | None = None,
    reread: bool = False,
) -> ClubReview | None:
    """Save the user's review of a club book.

    Open window: saves the personal review too (marking the book read) and refreshes the
    copy in every club with that book open. Returns None when it was cleared.
    Closed window or history book: a late review, only in the club. Allowed when they have
    none, or over one somebody else entered for them (an admin, or the history loader, which
    leaves entered_by empty); PermissionError when the one they have is their own."""
    if not is_member(db, user, club):
        raise ValueError("only members can review for the club")
    if club_book.club_id != club.id:
        raise ValueError("that book is not from this club")
    cleaned = validate_review(half_stars, text, finished_on)
    if _is_open(db, club, club_book):
        set_state(db, user, club_book.book, "read")
        set_review(
            db,
            user,
            club_book.book,
            half_stars,
            cleaned,
            reread=reread,
            finished_on=finished_on,
            favorite=favorite,
        )
        mirror_personal_review(db, user, club_book.book)
        return _find(db, user, club_book)

    if half_stars is None and not cleaned:
        raise EmptyReview("a late review needs a score or a text")
    review = _find(db, user, club_book)
    if review is None:
        review = ClubReview(club_book_id=club_book.id, user_id=user.id)
        db.add(review)
    elif review.entered_by_id == user.id:
        raise PermissionError("your review of this book is already saved")
    review.half_stars = half_stars
    review.review = cleaned or None
    review.favorite = favorite
    review.read_at = (
        finish_datetime(finished_on)
        if finished_on is not None
        else club_book.finished_at or club_book.started_at
    )
    review.late = True
    review.entered_by_id = user.id
    db.flush()
    return review


def reviews_of(db: Session, club_book: ClubBook) -> list[ClubReview]:
    """Reviews with a score or text, newest first; people who left the club included."""
    return list(
        db.scalars(
            select(ClubReview)
            .where(ClubReview.club_book_id == club_book.id, _HAS_CONTENT)
            .order_by(ClubReview.updated_at.desc(), ClubReview.id.desc())
        )
    )


def review_progress(db: Session, club_book: ClubBook) -> tuple[int, int]:
    """(current members who reviewed it, current members). Former members' reviews still
    show in the list, but are not part of "N de M"."""
    reviewed = db.scalar(
        select(func.count())
        .select_from(ClubReview)
        .join(
            ClubMember,
            (ClubMember.user_id == ClubReview.user_id)
            & (ClubMember.club_id == club_book.club_id)
            & ClubMember.blocked_at.is_(None),
        )
        .where(ClubReview.club_book_id == club_book.id, _HAS_CONTENT)
    )
    members = db.scalar(
        select(func.count())
        .select_from(ClubMember)
        .where(ClubMember.club_id == club_book.club_id, ClubMember.blocked_at.is_(None))
    )
    return reviewed, members
