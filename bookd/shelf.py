from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bookd import clock
from bookd.models import SHELF_STATES, Book, PastRead, ShelfEntry, User

MAX_REVIEW_CHARS = 5000


def _get_entry(db: Session, user: User, book: Book) -> ShelfEntry | None:
    return db.scalar(
        select(ShelfEntry).where(ShelfEntry.user_id == user.id, ShelfEntry.book_id == book.id)
    )


def set_state(db: Session, user: User, book: Book, state: str) -> ShelfEntry:
    """Create or update the entry. Stamps the want date; the read date only if unset."""
    if state not in SHELF_STATES:
        raise ValueError(f"unknown state: {state}")
    now = datetime.now(UTC)
    entry = _get_entry(db, user, book)
    if entry is None:
        entry = ShelfEntry(user_id=user.id, book_id=book.id, state=state)
        db.add(entry)
    elif entry.state == state:
        return entry
    entry.state = state
    entry.imported = False  # the reader just did something: that is news
    if state == "want":
        entry.want_at = now
    elif state == "read" and entry.read_at is None:  # never move the day it was finished
        entry.read_at = now
    db.flush()
    return entry


def validate_review(half_stars: int | None, text: str | None, finished_on: date | None) -> str:
    """Check a score, text and finish date; return the text stripped. Raises ValueError."""
    if half_stars is not None and not 1 <= half_stars <= 10:
        raise ValueError("half_stars must be between 1 and 10")
    cleaned = (text or "").strip()
    if len(cleaned) > MAX_REVIEW_CHARS:
        raise ValueError("review is too long")
    if finished_on is not None and finished_on > clock.local_now().date():
        raise ValueError("finish date is in the future")
    return cleaned


def finish_datetime(finished_on: date) -> datetime:
    """A finish day stored as noon UTC, so it shows as that day everywhere."""
    return datetime.combine(finished_on, time(12), tzinfo=UTC)


def set_review(
    db: Session,
    user: User,
    book: Book,
    half_stars: int | None,
    text: str | None,
    club_id: int | None = None,
    *,
    reread: bool = False,
    finished_on: date | None = None,
    favorite: bool | None = None,
) -> ShelfEntry:
    """Rate/review the latest read. With `reread`, the current read is archived first."""
    entry = _get_entry(db, user, book)
    if entry is None or entry.state != "read":
        raise ValueError("only a book marked as read can be rated or reviewed")
    cleaned = validate_review(half_stars, text, finished_on)
    if reread:
        if entry.read_at is not None:
            entry.past_reads.append(
                PastRead(read_at=entry.read_at, half_stars=entry.half_stars, review=entry.review)
            )
        entry.read_at = datetime.now(UTC)
        entry.club_id = None
    entry.half_stars = half_stars
    entry.review = cleaned or None
    if favorite is not None:
        entry.favorite = favorite
    if finished_on is not None:
        entry.read_at = finish_datetime(finished_on)
    if club_id is not None:
        entry.club_id = club_id
    db.flush()
    db.expire(entry, ["past_reads"])
    return entry


@dataclass(frozen=True)
class BookStats:
    average: float | None  # in stars (0.5 steps averaged), None when nobody rated it
    raters: int  # how many readers gave it a rating


def book_stats(db: Session, book: Book) -> BookStats:
    avg, raters = db.execute(
        select(func.avg(ShelfEntry.half_stars), func.count(ShelfEntry.half_stars)).where(
            ShelfEntry.book_id == book.id
        )
    ).one()
    return BookStats(float(avg) / 2 if avg is not None else None, raters)


def remove_entry(db: Session, user: User, book: Book) -> None:
    entry = _get_entry(db, user, book)
    if entry is not None:
        db.delete(entry)
        db.flush()
