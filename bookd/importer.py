"""Importing a Goodreads library: matching rows to the catalog and running the job."""

import hashlib
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime
from datetime import time as clock

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from bookd.catalog import BookHit, Catalog, CatalogUnavailable, get_catalog, save_book
from bookd.db import get_engine
from bookd.goodreads import GoodreadsRow, ImportFileError, search_title
from bookd.models import Book, ImportJob, ShelfEntry, User
from bookd.text import fold

ATTEMPTS = 3  # one try plus two retries


def _retry(call, retry_pause: float):
    for attempt in range(ATTEMPTS):
        try:
            return call()
        except CatalogUnavailable:
            if attempt == ATTEMPTS - 1:
                return None
            time.sleep(retry_pause)


def core_title(title: str) -> str:
    """The title without editions, subtitles or '... y otros cuentos' tails.

    'Tierra y Mar. Una reflexión...' -> 'Tierra y Mar'; 'Casa tomada [Cuento]' -> 'Casa tomada'.
    """
    text = re.sub(r"\s*[\[(][^\])]*[\])]", "", title)
    head = re.split(r"\s*(?::|\||\.\s|\s[-–—]\s)", text)[0]
    head = re.sub(r"[,]?\s+(?:and other|y otros|et autres)\s+\w+$", "", head, flags=re.I)
    head = head.strip()
    return head if len(head) >= 4 else search_title(title)


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(core_title(title)))


def _same_book(row: GoodreadsRow, hit: BookHit) -> bool:
    """Same core title (ignoring accents, punctuation, subtitles) and a shared author surname."""
    if _title_key(row.title) != _title_key(hit.title):
        return False
    if row.author and hit.author:
        return fold(row.author.split()[-1]) in fold(hit.author)
    return True


def match_row(catalog: Catalog, row: GoodreadsRow, retry_pause: float = 0.5) -> BookHit | None:
    """The catalog book for this row, or None (not found, or the catalog kept failing)."""
    for isbn in (row.isbn13, row.isbn10):
        if isbn:
            hit = _retry(lambda isbn=isbn: catalog.by_isbn(isbn), retry_pause)
            if hit:
                return hit
    title = search_title(row.title)
    core = core_title(row.title)
    queries = [title, f"{title} {row.author}" if row.author else None]
    if core != title:
        queries += [core, f"{core} {row.author}" if row.author else None]
    for query in queries:
        if not query:
            continue
        hits = _retry(lambda query=query: catalog.search(query), retry_pause) or []
        for hit in hits:
            if _same_book(row, hit):
                return hit
    return None


ACTIVE = ("queued", "running")
SHELVES = {"read": "read", "currently-reading": "reading", "to-read": "want"}


def create_job(db: Session, user: User, rows: list[GoodreadsRow]) -> ImportJob:
    if not rows:
        raise ImportFileError("No encontramos libros en el archivo.")
    active = db.scalar(
        select(ImportJob.id).where(ImportJob.user_id == user.id, ImportJob.status.in_(ACTIVE))
    )
    if active is not None:
        raise ImportFileError("Ya tenés una importación en curso. Esperá a que termine.")
    job = ImportJob(
        user_id=user.id, status="queued", rows=[asdict(r) for r in rows], total=len(rows)
    )
    db.add(job)
    db.flush()
    return job


def _key(title: str, author: str | None) -> tuple[str, str]:
    surname = fold(author.split()[-1]) if author and author.split() else ""
    return fold(search_title(title)), surname


def _noon(day: str | None) -> datetime | None:
    return datetime.combine(date.fromisoformat(day), clock(12), tzinfo=UTC) if day else None


def _local_book(db: Session, row: GoodreadsRow) -> Book:
    """A book Open Library could not match: kept locally until the reader links it."""
    ident = row.goodreads_id or hashlib.sha1(f"{row.title}|{row.author}".encode()).hexdigest()[:12]
    key = f"GR{ident}"
    book = db.scalar(select(Book).where(Book.open_library_id == key))
    if book is None:
        book = Book(open_library_id=key, title=row.title, author=row.author, year=row.year)
        db.add(book)
        db.flush()
    return book


def _fill_missing(entry: ShelfEntry, row: GoodreadsRow) -> None:
    """A re-import completes what an earlier import left empty, never what the reader set."""
    if not entry.imported or entry.state != "read" or SHELVES.get(row.shelf) != "read":
        return
    if entry.half_stars is None and row.half_stars is not None:
        entry.half_stars = row.half_stars
    if entry.review is None and row.review is not None:
        entry.review = row.review


def _import_row(db, user, row, catalog, owned, retry_pause) -> tuple[str, str | None]:
    state = SHELVES.get(row.shelf)
    if state is None:
        return "skipped", None
    key = _key(row.title, row.author)
    if key in owned:
        _fill_missing(owned[key], row)
        return "existing", None
    hit = match_row(catalog, row, retry_pause)
    book = save_book(db, hit) if hit else _local_book(db, row)
    current = db.scalar(
        select(ShelfEntry).where(ShelfEntry.user_id == user.id, ShelfEntry.book_id == book.id)
    )
    if current is not None:
        _fill_missing(current, row)
        return "existing", None
    entry = ShelfEntry(
        user_id=user.id,
        book_id=book.id,
        state=state,
        half_stars=row.half_stars if state == "read" else None,
        review=row.review if state == "read" else None,
        read_at=_noon(row.read_on or row.added_on) if state == "read" else None,
        want_at=_noon(row.added_on) if state == "want" else None,
        imported=True,
        pending_link=hit is None,
    )
    if row.added_on:
        entry.added_at = _noon(row.added_on)
    db.add(entry)
    db.flush()
    owned[key] = entry
    return ("matched" if hit else "pending"), state


def _count(job: ImportJob, kind: str, state: str | None) -> None:
    if kind in ("matched", "pending"):
        setattr(job, kind, getattr(job, kind) + 1)
        shelf = {"read": "shelf_read", "reading": "shelf_reading", "want": "shelf_want"}[state]
        setattr(job, shelf, getattr(job, shelf) + 1)
    elif kind == "existing":
        job.existing += 1
    else:
        job.skipped += 1


def run_job(
    session_factory: Callable,
    job_id: int,
    catalog: Catalog,
    pause: float = 0.3,
    retry_pause: float = 0.5,
) -> None:
    """Process the job row by row, committing after each so progress is visible and resumable."""
    with session_factory() as db:
        job = db.get(ImportJob, job_id)
        if job is None or job.status in ("done", "failed"):
            return
        job.status = "running"
        db.commit()
        user = db.get(User, job.user_id)
        owned = {
            _key(e.book.title, e.book.author): e
            for e in db.scalars(select(ShelfEntry).where(ShelfEntry.user_id == user.id))
        }
        try:
            for index in range(job.processed, job.total):
                row = GoodreadsRow(**job.rows[index])
                try:
                    with db.begin_nested():
                        kind, state = _import_row(db, user, row, catalog, owned, retry_pause)
                except Exception:
                    kind, state = "skipped", None
                _count(job, kind, state)
                job.processed = index + 1
                db.commit()
                if kind in ("matched", "pending") and pause:
                    time.sleep(pause)
        except Exception as exc:  # the job itself broke (e.g. database gone)
            db.rollback()
            job = db.get(ImportJob, job_id)
            job.status, job.error = "failed", str(exc)[:500]
            db.commit()
            return
        job.status = "done"
        job.finished_at = datetime.now(UTC)
        db.commit()


def _thread_main(job_id: int) -> None:
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    run_job(factory, job_id, get_catalog())


def launch(job_id: int) -> None:
    """Run the job on a background thread of this process."""
    threading.Thread(target=_thread_main, args=(job_id,), daemon=True).start()


def resume_unfinished(
    session_factory: Callable, start: Callable[[int], None] = launch
) -> list[int]:
    """After a restart, pick up imports that were queued or running."""
    with session_factory() as db:
        ids = list(db.scalars(select(ImportJob.id).where(ImportJob.status.in_(ACTIVE))))
    for job_id in ids:
        start(job_id)
    return ids
