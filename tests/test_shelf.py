from datetime import date

import pytest
from sqlalchemy import func, select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import ShelfEntry
from bookd.shelf import remove_entry, set_review, set_state


@pytest.fixture
def user(db):
    return upsert_google_user(db, "s1", "ana@example.com", "Ana")


@pytest.fixture
def book(db):
    return save_book(db, BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963))


def count(db):
    return db.scalar(select(func.count()).select_from(ShelfEntry))


def test_set_state_creates_then_updates_single_row(db, user, book):
    first = set_state(db, user, book, "want")
    second = set_state(db, user, book, "reading")
    assert first.id == second.id and second.state == "reading" and count(db) == 1


def test_read_sets_read_at_and_want_sets_want_at(db, user, book):
    entry = set_state(db, user, book, "want")
    assert entry.want_at is not None and entry.read_at is None
    entry = set_state(db, user, book, "read")
    assert entry.read_at is not None


def test_same_state_keeps_timestamps(db, user, book):
    entry = set_state(db, user, book, "read")
    stamp = entry.read_at
    assert set_state(db, user, book, "read").read_at == stamp


def test_unknown_state_rejected(db, user, book):
    with pytest.raises(ValueError):
        set_state(db, user, book, "finished")


def test_review_requires_read_state(db, user, book):
    set_state(db, user, book, "want")
    with pytest.raises(ValueError):
        set_review(db, user, book, 8, "Muy bueno")


def test_review_without_entry_rejected(db, user, book):
    with pytest.raises(ValueError):
        set_review(db, user, book, 8, "Muy bueno")


@pytest.mark.parametrize("stars", [0, 11, -1])
def test_half_stars_out_of_range_rejected(db, user, book, stars):
    set_state(db, user, book, "read")
    with pytest.raises(ValueError):
        set_review(db, user, book, stars, None)


def test_review_saves_rating_and_text_and_blank_text_becomes_none(db, user, book):
    set_state(db, user, book, "read")
    entry = set_review(db, user, book, 9, "  Imperdible  ")
    assert (entry.half_stars, entry.review) == (9, "Imperdible")
    assert set_review(db, user, book, 9, "   ").review is None


def test_remove_entry(db, user, book):
    set_state(db, user, book, "read")
    remove_entry(db, user, book)
    remove_entry(db, user, book)  # second call is a no-op
    assert count(db) == 0


def test_marking_read_again_keeps_the_day_it_was_finished(db, user, book):
    set_state(db, user, book, "read")
    set_review(db, user, book, 8, "", finished_on=date(2024, 12, 31))
    set_state(db, user, book, "reading")
    entry = set_state(db, user, book, "read")
    assert entry.read_at.date() == date(2024, 12, 31)
