"""Covers that came from Open Library are flagged until someone looks at them.

Open Library is edited like a wiki and sometimes holds the wrong picture for a book, so a book
saved with its cover is "pending" until it is approved or its cover is cleared. From the
server (inside the app container):

    python -m bookd.cover_review list          # pending books, as JSON
    python -m bookd.cover_review ok <book id>  # the cover is right
    python -m bookd.cover_review clear <book id>  # wrong: remove it (a generated one shows)
"""

import json
import sys
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from bookd.db import get_engine
from bookd.models import Book


def pending(db: Session) -> list[Book]:
    return list(
        db.scalars(
            select(Book)
            .where(Book.cover_source == "openlibrary", Book.cover_reviewed_at.is_(None))
            .order_by(Book.id)
        )
    )


def _book(db: Session, book_id: int) -> Book:
    book = db.get(Book, book_id)
    if book is None:
        raise LookupError(f"no book with id {book_id}")
    return book


def approve(db: Session, book_id: int) -> Book:
    book = _book(db, book_id)
    book.cover_reviewed_at = datetime.now(UTC)
    db.flush()
    return book


def clear(db: Session, book_id: int) -> Book:
    book = _book(db, book_id)
    book.cover_url = None
    book.cover_source = None
    book.cover_reviewed_at = datetime.now(UTC)
    db.flush()
    return book


@contextmanager
def session_scope():
    with sessionmaker(bind=get_engine(), expire_on_commit=False)() as session:
        yield session
        session.commit()


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("list", "ok", "clear") or (argv[0] != "list" and len(argv) != 2):
        print(__doc__, file=sys.stderr)
        return 2
    with session_scope() as db:
        if argv[0] == "list":
            print(
                json.dumps(
                    [
                        {
                            "id": b.id,
                            "catalog_id": b.open_library_id,
                            "title": b.title,
                            "author": b.author,
                            "year": b.year,
                            "cover_url": b.cover_url,
                            "book_url": f"/libro/{b.open_library_id}",
                        }
                        for b in pending(db)
                    ],
                    ensure_ascii=False,
                    indent=1,
                )
            )
            return 0
        try:
            (approve if argv[0] == "ok" else clear)(db, int(argv[1]))
        except (LookupError, ValueError) as error:
            print(error, file=sys.stderr)
            return 1
        print(f"{argv[0]}: book {argv[1]}")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
