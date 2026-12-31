"""One-off load of a club's past books and scores from a JSON file (see migration 0009).

The file is prepared by hand, lives outside the repository and is deleted once loaded.
Shape: {"club": str, "books": [{"catalog_id", "title", "author", "cover_url", "year",
"session": "YYYY-MM-DD", "proposed_by": handle, "open": bool, "scores": {handle: float|None}}]}.
Running it again changes nothing. It never calls a network service.
"""

import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bookd.models import Book, Club, ClubBook, ClubMember, ClubReview, ShelfEntry, User


@dataclass
class LoadReport:
    created_books: int = 0
    created_reviews: int = 0
    created_entries: int = 0
    skipped: list[str] = field(default_factory=list)
    club_found: bool = True


def to_half_stars(score: float) -> int:
    """A score out of 10, rounded half up and kept within 1..10 (7.5 -> 8, i.e. 4 stars)."""
    return max(1, min(10, math.floor(score + 0.5)))


def _session_noon(value: str) -> datetime:
    day = date.fromisoformat(value)
    return datetime(day.year, day.month, day.day, 12, tzinfo=UTC)


def _book(db: Session, item: dict, report: LoadReport) -> Book:
    book = db.scalar(select(Book).where(Book.open_library_id == item["catalog_id"]))
    if book is None:
        book = Book(
            open_library_id=item["catalog_id"],
            title=item["title"],
            author=item.get("author"),
            cover_url=item.get("cover_url"),
            year=item.get("year"),
        )
        db.add(book)
        db.flush()
        report.created_books += 1
    return book


def _club_book(
    db: Session, club: Club, book: Book, item: dict, session_at: datetime, proposer: int | None
) -> ClubBook:
    club_book = db.scalar(
        select(ClubBook)
        .where(ClubBook.club_id == club.id, ClubBook.book_id == book.id)
        .order_by(ClubBook.started_at.desc(), ClubBook.id.desc())
        .limit(1)
    )
    is_open = bool(item.get("open"))
    if club_book is None:
        club_book = ClubBook(
            club_id=club.id,
            book_id=book.id,
            chosen_by_id=None,
            is_history=not is_open,
            started_at=session_at,
            finished_at=None if is_open else session_at,
        )
        db.add(club_book)
    elif is_open:
        club_book.is_history = False
        club_book.finished_at = None
    elif club_book.finished_at is None:
        # The file says this book is over: it must not stay the current one.
        club_book.finished_at = session_at
    if proposer is not None:
        club_book.proposed_by_id = proposer
    db.flush()
    return club_book


def load_club_history(db: Session, data: dict) -> LoadReport:
    report = LoadReport()
    books = data.get("books", [])
    if sum(1 for item in books if item.get("open")) > 1:
        raise ValueError("at most one book can be open")

    # A club is found by its invite token when the file has one; by name only when exactly one
    # club has that name (names are not unique: guessing could load into somebody else's club).
    if data.get("club_token"):
        matches = list(db.scalars(select(Club).where(Club.invite_token == data["club_token"])))
    else:
        wanted = str(data.get("club", "")).strip().lower()
        matches = list(db.scalars(select(Club).where(func.lower(Club.name) == wanted)))
    if len(matches) > 1:
        raise ValueError("more than one club has that name: put its club_token in the file")
    if not matches:
        report.club_found = False
        return report
    club = matches[0]

    members = {
        handle: user_id
        for handle, user_id in db.execute(
            select(User.handle, User.id)
            .join(ClubMember, ClubMember.user_id == User.id)
            .where(ClubMember.club_id == club.id, ClubMember.blocked_at.is_(None))
        )
    }

    def member(handle: str | None, what: str) -> int | None:
        if handle is None:
            return None
        if handle not in members:
            report.skipped.append(f"{what}: {handle} is not a member of the club")
            return None
        return members[handle]

    for item in books:
        session_at = _session_noon(item["session"])
        is_open = bool(item.get("open"))
        book = _book(db, item, report)
        proposer = member(item.get("proposed_by"), f"proposed_by of {item['catalog_id']}")
        if is_open:
            # Like designating a book: any other open window of the club closes.
            for other in db.scalars(
                select(ClubBook).where(
                    ClubBook.club_id == club.id,
                    ClubBook.book_id != book.id,
                    ClubBook.finished_at.is_(None),
                )
            ):
                other.finished_at = datetime.now(UTC)
        club_book = _club_book(db, club, book, item, session_at, proposer)

        for handle, score in (item.get("scores") or {}).items():
            if score is None:
                continue
            user_id = member(handle, f"score for {item['catalog_id']}")
            if user_id is None:
                continue
            half_stars = to_half_stars(score)

            review = db.scalar(
                select(ClubReview).where(
                    ClubReview.club_book_id == club_book.id, ClubReview.user_id == user_id
                )
            )
            if review is None:
                review = ClubReview(club_book_id=club_book.id, user_id=user_id)
                db.add(review)
                report.created_reviews += 1
            review.half_stars = half_stars
            review.late = not is_open  # a history book's window is long closed
            review.entered_by_id = None
            review.read_at = session_at

            entry = db.scalar(
                select(ShelfEntry).where(
                    ShelfEntry.user_id == user_id, ShelfEntry.book_id == book.id
                )
            )
            if entry is None:
                db.add(
                    ShelfEntry(
                        user_id=user_id,
                        book_id=book.id,
                        state="read",
                        read_at=session_at,
                        half_stars=half_stars,
                        imported=True,
                        pending_link=False,
                    )
                )
                report.created_entries += 1
            elif is_open:
                # Same as saving a review for the open book from the club screen.
                entry.half_stars = half_stars
                if entry.state != "read":
                    entry.state = "read"
                    entry.read_at = entry.read_at or session_at
            db.flush()
    return report
