"""The "Por vincular" inbox: imported books that Open Library could not match."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from bookd.catalog import BookHit, save_book
from bookd.models import Book, ClubBook, ShelfEntry, User


def pending_entries(db: Session, user: User) -> list[ShelfEntry]:
    return list(
        db.scalars(
            select(ShelfEntry)
            .where(ShelfEntry.user_id == user.id, ShelfEntry.pending_link.is_(True))
            .order_by(ShelfEntry.id)
        )
    )


def get_pending(db: Session, user: User, entry_id: int) -> ShelfEntry | None:
    """The reader's own pending entry, or None (not theirs, not pending, not found)."""
    entry = db.get(ShelfEntry, entry_id)
    if entry is None or entry.user_id != user.id or not entry.pending_link:
        return None
    return entry


def _drop_if_orphan(db: Session, book: Book) -> None:
    """Delete a local placeholder book once no shelf and no club uses it."""
    if not book.open_library_id.startswith("GR"):
        return
    used = db.scalar(select(ShelfEntry.id).where(ShelfEntry.book_id == book.id).limit(1))
    used = used or db.scalar(select(ClubBook.id).where(ClubBook.book_id == book.id).limit(1))
    if used is None:
        db.delete(book)
        db.flush()


def link_entry(db: Session, user: User, entry: ShelfEntry, hit: BookHit) -> bool:
    """Move the entry to the catalog book. False when the reader already owned that book:
    the existing entry wins and this one is dropped."""
    placeholder = entry.book
    target = save_book(db, hit)
    owned = db.scalar(
        select(ShelfEntry.id).where(
            ShelfEntry.user_id == user.id,
            ShelfEntry.book_id == target.id,
            ShelfEntry.id != entry.id,
        )
    )
    if owned is not None:
        db.delete(entry)
        linked = False
    else:
        entry.book = target
        entry.pending_link = False
        linked = True
    db.flush()
    _drop_if_orphan(db, placeholder)
    return linked


def keep_entry(db: Session, entry: ShelfEntry) -> None:
    entry.pending_link = False
    db.flush()


def remove_pending(db: Session, entry: ShelfEntry) -> None:
    placeholder = entry.book
    db.delete(entry)
    db.flush()
    _drop_if_orphan(db, placeholder)
