import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import ImportJob, ShelfEntry
from bookd.shelf import set_review, set_state
from bookd.social import feed, follow


@pytest.fixture
def pair(db):
    me = upsert_google_user(db, "s-im1", "me@example.com", "Me")
    other = upsert_google_user(db, "s-im2", "other@example.com", "Other")
    follow(db, me, other)
    return me, other


def book(db, n):
    return save_book(db, BookHit(f"OL{n}W", f"Libro {n}", None, None, None))


def test_feed_ignores_imported_entries(db, pair):
    me, other = pair
    set_state(db, other, book(db, 1), "read")
    set_state(db, other, book(db, 2), "want")
    db.query(ShelfEntry).update({"imported": True})
    db.flush()
    assert feed(db, me) == []


def test_feed_still_shows_normal_entries(db, pair):
    me, other = pair
    set_state(db, other, book(db, 1), "read")
    assert len(feed(db, me)) == 1


def test_changing_state_of_imported_entry_makes_it_a_real_event(db, pair):
    me, other = pair
    entry = set_state(db, other, book(db, 1), "want")
    entry.imported = True
    db.flush()
    assert feed(db, me) == []
    set_state(db, other, entry.book, "read")
    assert entry.imported is False and len(feed(db, me)) == 1


def test_editing_the_review_keeps_the_entry_imported(db, pair):
    _, other = pair
    entry = set_state(db, other, book(db, 1), "read")
    entry.imported = True
    db.flush()
    set_review(db, other, entry.book, 8, "ok")
    assert entry.imported is True


def test_flags_default_to_false(db, pair):
    _, other = pair
    entry = set_state(db, other, book(db, 1), "want")
    assert entry.imported is False and entry.pending_link is False


def test_deleting_user_deletes_import_jobs(db):
    user = upsert_google_user(db, "s-im3", "gone@example.com", "Gone")
    db.add(ImportJob(user_id=user.id, status="done", rows=[], total=0))
    db.flush()
    db.delete(user)
    db.flush()
    assert db.query(ImportJob).count() == 0
