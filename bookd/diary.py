"""The reading diary: every finished read of a reader, re-reads included, month by month."""

from dataclasses import dataclass
from datetime import datetime
from itertools import groupby

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from bookd import clock
from bookd.models import Book, ShelfEntry, User

MONTHS = (
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


@dataclass(frozen=True)
class DiaryRow:
    read_at: datetime
    book: Book
    half_stars: int | None
    favorite: bool  # the heart belongs to the book, so only its latest read shows it
    is_reread: bool


def diary(db: Session, owner: User, limit: int = 1000) -> list[DiaryRow]:
    """Reads of `owner`, newest first. Each past read of a re-read book is its own row."""
    entries = db.scalars(
        select(ShelfEntry)
        .where(ShelfEntry.user_id == owner.id, ShelfEntry.state == "read")
        .options(selectinload(ShelfEntry.book), selectinload(ShelfEntry.past_reads))
    )
    rows: list[DiaryRow] = []
    for entry in entries:
        rows.append(
            DiaryRow(
                read_at=(entry.read_at or entry.updated_at).astimezone(clock.LOCAL),
                book=entry.book,
                half_stars=entry.half_stars,
                favorite=entry.favorite,
                is_reread=False,
            )
        )
        rows.extend(
            DiaryRow(past.read_at.astimezone(clock.LOCAL), entry.book, past.half_stars, False, True)
            for past in entry.past_reads
        )
    rows.sort(key=lambda row: row.read_at, reverse=True)
    return rows[:limit]


def group_by_month(rows: list[DiaryRow]) -> list[tuple[str, list[DiaryRow]]]:
    """[('Diciembre 2026', [rows...]), ...] keeping the newest-first order."""
    return [
        (f"{MONTHS[month - 1]} {year}", list(group))
        for (year, month), group in groupby(rows, key=lambda r: (r.read_at.year, r.read_at.month))
    ]
