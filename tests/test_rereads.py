from datetime import UTC, date, datetime, timedelta

import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import PastRead
from bookd.shelf import remove_entry, set_review, set_state


@pytest.fixture
def reader(db):
    return upsert_google_user(db, "s-re", "re@example.com", "Re")


@pytest.fixture
def book(db):
    return save_book(db, BookHit("OL7W", "Dune", "Frank Herbert", None, 1965))


def test_reread_archives_previous_read_and_stores_new(db, reader, book):
    set_state(db, reader, book, "read")
    set_review(db, reader, book, 8, "Largo pero lindo", finished_on=date(2024, 3, 1))
    entry = set_review(db, reader, book, 10, "Ahora lo entendí", reread=True)
    assert (entry.half_stars, entry.review) == (10, "Ahora lo entendí")
    assert entry.read_count == 2
    old = entry.past_reads[0]
    assert (old.half_stars, old.review) == (8, "Largo pero lindo")
    assert old.read_at.date() == date(2024, 3, 1)


def test_plain_review_overwrites_without_archiving(db, reader, book):
    set_state(db, reader, book, "read")
    set_review(db, reader, book, 6, "Bien")
    entry = set_review(db, reader, book, 8, "Mejor")
    assert entry.read_count == 1 and entry.past_reads == []
    assert (entry.half_stars, entry.review) == (8, "Mejor")


def test_finished_on_sets_read_at_and_future_is_rejected(db, reader, book):
    set_state(db, reader, book, "read")
    entry = set_review(db, reader, book, None, None, finished_on=date(2023, 12, 25))
    assert entry.read_at.date() == date(2023, 12, 25)
    tomorrow = (datetime.now(UTC) + timedelta(days=2)).date()
    with pytest.raises(ValueError):
        set_review(db, reader, book, None, None, finished_on=tomorrow)


def test_reread_with_only_a_date_still_archives_it(db, reader, book):
    set_state(db, reader, book, "read")
    set_review(db, reader, book, None, None, finished_on=date(2022, 5, 5))
    entry = set_review(db, reader, book, 9, "Otra vez", reread=True)
    assert [p.read_at.date() for p in entry.past_reads] == [date(2022, 5, 5)]
    assert entry.read_count == 2


def test_past_reads_newest_first_and_count_grows(db, reader, book):
    set_state(db, reader, book, "read")
    set_review(db, reader, book, 4, "uno", finished_on=date(2021, 1, 1))
    set_review(db, reader, book, 6, "dos", reread=True, finished_on=date(2022, 1, 1))
    entry = set_review(db, reader, book, 8, "tres", reread=True, finished_on=date(2023, 1, 1))
    assert entry.read_count == 3
    assert [p.review for p in entry.past_reads] == ["dos", "uno"]


def test_removing_entry_removes_archived_reads(db, reader, book):
    set_state(db, reader, book, "read")
    set_review(db, reader, book, 4, "uno")
    set_review(db, reader, book, 6, "dos", reread=True)
    remove_entry(db, reader, book)
    assert db.query(PastRead).count() == 0


def test_day_filter_is_spanish_short_date():
    from bookd.templating import day

    assert day(datetime(2025, 6, 15, 12, tzinfo=UTC)) == "15 jun 2025"
