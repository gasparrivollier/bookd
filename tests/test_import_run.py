from contextlib import nullcontext
from datetime import date

import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.goodreads import GoodreadsRow, ImportFileError
from bookd.importer import create_job, resume_unfinished, run_job
from bookd.models import Book, ImportJob, ShelfEntry
from bookd.shelf import set_state
from bookd.social import feed, follow

DUNE = BookHit("OL893414W", "Dune", "Frank Herbert", None, 1965)


def gr(id_, title, shelf="read", stars=8, read_on="2024-03-15", added_on="2023-12-01", **kw):
    base = dict(
        goodreads_id=id_, title=title, author="Frank Herbert", isbn13=None, isbn10=None,
        year=1965, shelf=shelf, half_stars=stars, read_on=read_on, added_on=added_on,
        review="Muy bueno",
    )  # fmt: skip
    return GoodreadsRow(**{**base, **kw})


@pytest.fixture
def reader(db):
    return upsert_google_user(db, "s-run1", "run@example.com", "Run")


def go(db, reader, catalog, rows):
    job = create_job(db, reader, rows)
    run_job(lambda: nullcontext(db), job.id, catalog, pause=0, retry_pause=0)
    db.refresh(job)
    return job


def test_read_row_maps_everything(db, reader, catalog):
    catalog.books = [DUNE]
    job = go(db, reader, catalog, [gr("1", "Dune (Dune, #1)")])
    entry = db.query(ShelfEntry).one()
    assert (entry.state, entry.half_stars, entry.review) == ("read", 8, "Muy bueno")
    assert entry.read_at.date() == date(2024, 3, 15)
    assert entry.book.open_library_id == "OL893414W"
    assert (entry.imported, entry.pending_link) == (True, False)
    assert (job.status, job.processed, job.total, job.matched, job.shelf_read) == (
        "done", 1, 1, 1, 1,
    )  # fmt: skip
    assert job.finished_at is not None


def test_to_read_and_reading_rows(db, reader, catalog):
    catalog.books = [DUNE, BookHit("OL2W", "Rayuela", "Julio Cortázar", None, 1963)]
    rows = [
        gr("1", "Dune", shelf="to-read", stars=None, read_on=None, review=None),
        gr("2", "Rayuela", shelf="currently-reading", stars=None, author="Julio Cortázar"),
    ]
    job = go(db, reader, catalog, rows)
    states = {e.book.title: e for e in db.query(ShelfEntry)}
    assert states["Dune"].state == "want" and states["Dune"].want_at.date() == date(2023, 12, 1)
    assert states["Rayuela"].state == "reading"
    assert (job.shelf_want, job.shelf_reading) == (1, 1)


def test_read_without_date_read_falls_back_to_date_added(db, reader, catalog):
    catalog.books = [DUNE]
    go(db, reader, catalog, [gr("1", "Dune", read_on=None, added_on="2022-02-02")])
    assert db.query(ShelfEntry).one().read_at.date() == date(2022, 2, 2)


def test_unmatched_row_becomes_local_book_waiting_in_the_inbox(db, reader, catalog):
    job = go(db, reader, catalog, [gr("555", "Libro raro", author="Autor X", year=1999)])
    entry = db.query(ShelfEntry).one()
    assert entry.pending_link is True and entry.imported is True
    book = entry.book
    assert (book.open_library_id, book.title, book.author, book.year) == (
        "GR555", "Libro raro", "Autor X", 1999,
    )  # fmt: skip
    assert book.cover_url is None and (job.pending, job.matched) == (1, 0)


def test_catalog_down_sends_rows_to_the_inbox_without_losing_them(db, reader, catalog):
    catalog.down = True
    job = go(db, reader, catalog, [gr("1", "Dune"), gr("2", "Otro")])
    assert db.query(ShelfEntry).filter_by(pending_link=True).count() == 2
    assert job.status == "done" and job.pending == 2


def test_existing_entries_are_untouched_and_counted(db, reader, catalog):
    catalog.books = [DUNE]
    mine = set_state(db, reader, save_book(db, DUNE), "reading")
    job = go(db, reader, catalog, [gr("1", "Dune", shelf="read")])
    assert db.query(ShelfEntry).count() == 1
    assert (mine.state, mine.imported, mine.half_stars) == ("reading", False, None)
    assert job.existing == 1 and job.matched == 0


def test_running_the_same_file_twice_changes_nothing(db, reader, catalog):
    catalog.books = [DUNE]
    rows = [gr("1", "Dune"), gr("2", "Libro raro", author="Autor X")]
    go(db, reader, catalog, rows)
    second = go(db, reader, catalog, rows)
    assert db.query(ShelfEntry).count() == 2
    assert (second.existing, second.matched, second.pending) == (2, 0, 0)


def test_unmatched_row_is_not_duplicated_after_the_reader_linked_it_by_hand(db, reader, catalog):
    real = save_book(db, BookHit("OL9W", "Libro raro", "Autor X", None, 1999))
    set_state(db, reader, real, "read")
    job = go(db, reader, catalog, [gr("555", "Libro raro", author="Autor X")])
    assert db.query(ShelfEntry).count() == 1 and job.existing == 1


def test_rows_on_custom_shelves_are_skipped_and_counted(db, reader, catalog):
    job = go(db, reader, catalog, [gr("1", "Dune", shelf="my-custom-shelf")])
    assert db.query(ShelfEntry).count() == 0 and job.skipped == 1 and job.status == "done"


def test_import_never_reaches_followers_feed(db, reader, catalog):
    catalog.books = [DUNE]
    fan = upsert_google_user(db, "s-run2", "fan@example.com", "Fan")
    follow(db, fan, reader)
    go(db, reader, catalog, [gr("1", "Dune"), gr("2", "Libro raro")])
    assert feed(db, fan) == []


def test_only_one_active_import_per_reader(db, reader, catalog):
    create_job(db, reader, [gr("1", "Dune")])
    with pytest.raises(ImportFileError) as err:
        create_job(db, reader, [gr("2", "Otro")])
    assert "en curso" in str(err.value)


def test_empty_file_is_rejected(db, reader):
    with pytest.raises(ImportFileError):
        create_job(db, reader, [])


def test_a_finished_import_does_not_block_the_next_one(db, reader, catalog):
    go(db, reader, catalog, [gr("1", "Dune")])
    assert create_job(db, reader, [gr("2", "Otro")]).status == "queued"


def test_resume_continues_from_processed(db, reader, catalog):
    catalog.books = [DUNE]
    job = create_job(db, reader, [gr("1", "Dune"), gr("2", "Libro raro")])
    job.status, job.processed, job.shelf_read, job.matched = "running", 1, 1, 1
    started = []
    resume_unfinished(lambda: nullcontext(db), start=started.append)
    assert started == [job.id]
    run_job(lambda: nullcontext(db), job.id, catalog, pause=0, retry_pause=0)
    db.refresh(job)
    assert job.processed == 2 and job.status == "done"
    assert [e.book.open_library_id for e in db.query(ShelfEntry)] == ["GR2"]


def test_bad_row_does_not_stop_the_import(db, reader, catalog):
    catalog.books = [DUNE]
    rows = [gr("1", "Dune", stars=99), gr("2", "Libro raro", author="Autor X")]
    job = go(db, reader, catalog, rows)
    assert job.status == "done" and job.processed == 2 and job.skipped >= 1
    assert db.query(Book).filter_by(open_library_id="GR2").count() == 1
    assert db.query(ImportJob).count() == 1


def test_reimport_fills_missing_rating_and_review_on_untouched_imported_entries(
    db, reader, catalog
):
    catalog.books = [DUNE]
    go(db, reader, catalog, [gr("1", "Dune", stars=None, review=None)])
    entry = db.query(ShelfEntry).one()
    assert (entry.half_stars, entry.review) == (None, None)
    job = go(db, reader, catalog, [gr("1", "Dune", stars=9, review="Genial")])
    db.refresh(entry)
    assert (entry.half_stars, entry.review) == (9, "Genial")
    assert db.query(ShelfEntry).count() == 1 and job.existing == 1


def test_reimport_never_overwrites_what_the_reader_set(db, reader, catalog):
    catalog.books = [DUNE]
    go(db, reader, catalog, [gr("1", "Dune", stars=None, review=None)])
    entry = db.query(ShelfEntry).one()
    entry.half_stars, entry.review = 3, "Mi opinión"
    go(db, reader, catalog, [gr("1", "Dune", stars=9, review="Genial")])
    db.refresh(entry)
    assert (entry.half_stars, entry.review) == (3, "Mi opinión")


def test_reimport_does_not_touch_entries_the_reader_added_themselves(db, reader, catalog):
    catalog.books = [DUNE]
    mine = set_state(db, reader, save_book(db, DUNE), "read")
    go(db, reader, catalog, [gr("1", "Dune", stars=9, review="Genial")])
    assert (mine.half_stars, mine.review) == (None, None)
