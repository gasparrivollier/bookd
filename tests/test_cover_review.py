"""Covers from Open Library are flagged for a human (or an agent) to look at."""

import json

import pytest
from sqlalchemy import select

from bookd.catalog import BookHit, cover_source_of, save_book
from bookd.cover_review import approve, clear, main, pending
from bookd.models import Book

OL = "https://covers.openlibrary.org/b/id/1-M.jpg"
GB = "https://books.google.com/books/content?id=x&zoom=1"


@pytest.mark.parametrize(
    ("url", "source"), [(OL, "openlibrary"), (GB, "google"), (None, None), ("", None)]
)
def test_cover_source_is_read_from_the_url(url, source):
    assert cover_source_of(url) == source


def test_saving_a_book_records_where_its_cover_came_from(db):
    a = save_book(db, BookHit("OL1W", "Uno", "A", OL, None))
    b = save_book(db, BookHit("GB1", "Dos", "B", GB, None))
    c = save_book(db, BookHit("OL3W", "Tres", "C", None, None))
    assert (a.cover_source, b.cover_source, c.cover_source) == ("openlibrary", "google", None)
    assert a.cover_reviewed_at is None


def test_only_unreviewed_open_library_covers_are_pending(db):
    a = save_book(db, BookHit("OL1W", "Uno", "A", OL, None))
    save_book(db, BookHit("GB1", "Dos", "B", GB, None))
    save_book(db, BookHit("OL3W", "Tres", "C", None, None))
    assert [b.id for b in pending(db)] == [a.id]


def test_approving_takes_it_out_of_the_list_and_keeps_the_cover(db):
    a = save_book(db, BookHit("OL1W", "Uno", "A", OL, None))
    approve(db, a.id)
    assert pending(db) == [] and a.cover_url == OL and a.cover_reviewed_at is not None


def test_clearing_removes_a_wrong_cover_and_resolves_it(db):
    a = save_book(db, BookHit("OL1W", "Uno", "A", OL, None))
    clear(db, a.id)
    assert a.cover_url is None and a.cover_source is None and pending(db) == []


def test_unknown_book_is_an_error(db):
    with pytest.raises(LookupError):
        approve(db, 999999)


def test_cli_lists_pending_as_json_and_acts(db, capsys, monkeypatch):
    a = save_book(db, BookHit("OL1W", "Uno", "Autora", OL, 1999))
    db.commit()
    monkeypatch.setattr("bookd.cover_review.session_scope", lambda: _Reuse(db))
    assert main(["list"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed == [
        {
            "id": a.id,
            "catalog_id": "OL1W",
            "title": "Uno",
            "author": "Autora",
            "year": 1999,
            "cover_url": OL,
            "book_url": "/libro/OL1W",
        }
    ]
    assert main(["clear", str(a.id)]) == 0
    assert db.scalar(select(Book.cover_url).where(Book.id == a.id)) is None
    assert main(["ok", "999999"]) == 1
    assert main([]) == 2


class _Reuse:
    """Lets the CLI run inside the test's own session."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        self.db.flush()
        return False
