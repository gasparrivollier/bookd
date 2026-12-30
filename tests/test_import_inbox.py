import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.inbox import (
    get_pending,
    keep_entry,
    link_entry,
    pending_entries,
    remove_pending,
)
from bookd.models import Book, ShelfEntry
from bookd.shelf import set_review, set_state

REAL = BookHit("OL77W", "Libro raro", "Autor X", "http://c/x.jpg", 1999)


@pytest.fixture
def reader(db):
    return upsert_google_user(db, "s-in1", "in1@example.com", "In")


def placeholder(db, reader, ident="GR555", state="read", stars=8, review="Muy bueno"):
    book = Book(open_library_id=ident, title="Libro raro", author="Autor X", year=1999)
    db.add(book)
    db.flush()
    entry = ShelfEntry(
        user_id=reader.id, book_id=book.id, state=state, half_stars=stars, review=review,
        imported=True, pending_link=True,
    )  # fmt: skip
    db.add(entry)
    db.flush()
    return entry


def test_pending_entries_lists_only_my_flagged_entries(db, reader):
    mine = placeholder(db, reader)
    other = upsert_google_user(db, "s-in2", "in2@example.com", "Other")
    placeholder(db, other, ident="GR556")
    set_state(db, reader, save_book(db, REAL), "want")
    assert pending_entries(db, reader) == [mine]


def test_get_pending_refuses_other_readers_and_unflagged_entries(db, reader):
    mine = placeholder(db, reader)
    other = upsert_google_user(db, "s-in3", "in3@example.com", "Other")
    assert get_pending(db, reader, mine.id) == mine
    assert get_pending(db, other, mine.id) is None
    mine.pending_link = False
    assert get_pending(db, reader, mine.id) is None


def test_link_moves_the_entry_to_the_catalog_book(db, reader):
    entry = placeholder(db, reader)
    assert link_entry(db, reader, entry, REAL) is True
    assert entry.book.open_library_id == "OL77W" and entry.book.cover_url == "http://c/x.jpg"
    assert (entry.state, entry.half_stars, entry.review) == ("read", 8, "Muy bueno")
    assert (entry.pending_link, entry.imported) == (False, True)
    assert db.query(Book).filter_by(open_library_id="GR555").count() == 0


def test_link_keeps_the_existing_entry_when_reader_already_has_the_target(db, reader):
    target = save_book(db, REAL)
    mine = set_state(db, reader, target, "reading")
    entry = placeholder(db, reader)
    assert link_entry(db, reader, entry, REAL) is False
    assert db.query(ShelfEntry).filter_by(user_id=reader.id).all() == [mine]
    assert mine.state == "reading"


def test_placeholder_book_survives_while_another_reader_uses_it(db, reader):
    other = upsert_google_user(db, "s-in4", "in4@example.com", "Other")
    entry = placeholder(db, reader)
    db.add(ShelfEntry(user_id=other.id, book_id=entry.book_id, state="want", pending_link=True))
    db.flush()
    link_entry(db, reader, entry, REAL)
    assert db.query(Book).filter_by(open_library_id="GR555").count() == 1


def test_keep_clears_the_flag_and_leaves_the_book_as_is(db, reader):
    entry = placeholder(db, reader)
    keep_entry(db, entry)
    assert entry.pending_link is False and entry.book.open_library_id == "GR555"
    assert pending_entries(db, reader) == []


def test_remove_deletes_entry_and_orphan_placeholder(db, reader):
    entry = placeholder(db, reader)
    remove_pending(db, entry)
    assert db.query(ShelfEntry).count() == 0
    assert db.query(Book).filter_by(open_library_id="GR555").count() == 0


def test_linked_entry_can_still_be_reviewed_normally(db, reader):
    entry = placeholder(db, reader)
    link_entry(db, reader, entry, REAL)
    set_review(db, reader, entry.book, 10, "Mejor aún")
    assert entry.half_stars == 10
