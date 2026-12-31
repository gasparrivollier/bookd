"""Numbers about a club's reading. Rankings and totals count only books whose window has
closed (plus history books); the open book shows a partial average on its own only."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bookd.models import Book, Club, ClubBook, ClubMember, ClubReview, User

MIN_RATERS = 2  # a book needs this many scores to enter the rankings


@dataclass(frozen=True)
class ClubSummary:
    books: int
    reviews: int
    average: float | None
    months: int


@dataclass(frozen=True)
class BookScore:
    club_book: ClubBook
    average: float
    raters: int


@dataclass(frozen=True)
class MemberStat:
    user: User
    is_admin: bool
    reviews: int
    average: float | None
    proposed: int


@dataclass(frozen=True)
class Highlights:
    highest: MemberStat | None
    toughest: MemberStat | None
    best_book_proposer: User | None


def _stars(half_stars_values: list[int]) -> float | None:
    return sum(half_stars_values) / len(half_stars_values) / 2 if half_stars_values else None


def book_average(db: Session, club_book: ClubBook) -> tuple[float | None, int]:
    """(average in stars, number of scores) of one club book, whoever wrote them."""
    values = list(
        db.scalars(
            select(ClubReview.half_stars).where(
                ClubReview.club_book_id == club_book.id, ClubReview.half_stars.is_not(None)
            )
        )
    )
    return _stars(values), len(values)


def _closed_books(db: Session, club: Club) -> list[ClubBook]:
    return list(
        db.scalars(
            select(ClubBook)
            .join(Book, Book.id == ClubBook.book_id)
            .where(ClubBook.club_id == club.id, ClubBook.finished_at.is_not(None))
            .order_by(Book.title, ClubBook.id)
        )
    )


def _scores_by_book(db: Session, club: Club) -> dict[int, list[int]]:
    """half_stars of every scored review, by club book, for closed books only."""
    rows = db.execute(
        select(ClubReview.club_book_id, ClubReview.half_stars)
        .join(ClubBook, ClubBook.id == ClubReview.club_book_id)
        .where(
            ClubBook.club_id == club.id,
            ClubBook.finished_at.is_not(None),
            ClubReview.half_stars.is_not(None),
        )
    )
    scores: dict[int, list[int]] = {}
    for book_id, half_stars in rows:
        scores.setdefault(book_id, []).append(half_stars)
    return scores


def club_summary(db: Session, club: Club) -> ClubSummary:
    closed = _closed_books(db, club)
    if not closed:
        return ClubSummary(0, 0, None, 0)
    reviews = db.scalar(
        select(func.count())
        .select_from(ClubReview)
        .join(ClubBook, ClubBook.id == ClubReview.club_book_id)
        .where(
            ClubBook.club_id == club.id,
            ClubBook.finished_at.is_not(None),
            (ClubReview.half_stars.is_not(None)) | (ClubReview.review.is_not(None)),
        )
    )
    every_score = [v for values in _scores_by_book(db, club).values() for v in values]
    first = min(b.started_at for b in closed)
    now = datetime.now(UTC)
    months = max(1, (now.year - first.year) * 12 + now.month - first.month)
    return ClubSummary(len(closed), reviews, _stars(every_score), months)


def rankings(db: Session, club: Club, limit: int = 3) -> tuple[list[BookScore], list[BookScore]]:
    """(most liked, least liked). Books with fewer than two scores do not rank, and a book
    never appears in both lists."""
    scores = _scores_by_book(db, club)
    ranked = [
        BookScore(b, _stars(scores[b.id]), len(scores[b.id]))
        for b in _closed_books(db, club)  # title order makes ties stable
        if len(scores.get(b.id, [])) >= MIN_RATERS
    ]
    best_first = sorted(ranked, key=lambda s: -s.average)
    top = min(limit, (len(best_first) + 1) // 2)  # leave something for the other list
    best = best_first[:top]
    rest = best_first[top:]
    worst = sorted(rest, key=lambda s: s.average)[:limit]
    return best, worst


def member_stats(db: Session, club: Club) -> list[MemberStat]:
    """One row per current member: reviews written, average given, books proposed."""
    members = list(
        db.execute(
            select(ClubMember, User)
            .join(User, User.id == ClubMember.user_id)
            .where(ClubMember.club_id == club.id, ClubMember.blocked_at.is_(None))
            .order_by(ClubMember.is_admin.desc(), ClubMember.joined_at, ClubMember.id)
        )
    )
    given: dict[int, list[int]] = {}
    written: dict[int, int] = {}
    for user_id, half_stars, review in db.execute(
        select(ClubReview.user_id, ClubReview.half_stars, ClubReview.review)
        .join(ClubBook, ClubBook.id == ClubReview.club_book_id)
        .where(ClubBook.club_id == club.id)
    ):
        if half_stars is None and review is None:
            continue
        written[user_id] = written.get(user_id, 0) + 1
        if half_stars is not None:
            given.setdefault(user_id, []).append(half_stars)
    proposed = dict(
        db.execute(
            select(ClubBook.proposed_by_id, func.count())
            .where(ClubBook.club_id == club.id, ClubBook.proposed_by_id.is_not(None))
            .group_by(ClubBook.proposed_by_id)
        ).all()
    )
    return [
        MemberStat(
            user=user,
            is_admin=member.is_admin,
            reviews=written.get(user.id, 0),
            average=_stars(given.get(user.id, [])),
            proposed=proposed.get(user.id, 0),
        )
        for member, user in members
    ]


def highlights(db: Session, club: Club) -> Highlights:
    """Who scores highest and lowest, and whose proposals the club liked best. Needs at
    least two people with scores to say anything."""
    rated = [m for m in member_stats(db, club) if m.average is not None]
    highest = toughest = None
    if len(rated) >= MIN_RATERS:
        highest = max(rated, key=lambda m: m.average)
        toughest = min(rated, key=lambda m: m.average)
    scores = _scores_by_book(db, club)
    per_proposer: dict[int, list[float]] = {}
    for book in _closed_books(db, club):
        if book.proposed_by_id is not None and len(scores.get(book.id, [])) >= 1:
            per_proposer.setdefault(book.proposed_by_id, []).append(_stars(scores[book.id]))
    best = None
    if len(per_proposer) >= MIN_RATERS:
        best_id = max(
            sorted(per_proposer), key=lambda uid: sum(per_proposer[uid]) / len(per_proposer[uid])
        )
        best = db.get(User, best_id)
    return Highlights(highest, toughest, best)
