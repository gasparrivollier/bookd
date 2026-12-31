"""One-off load of a club's history from a JSON file (module and migration 0009).

Everything here is invented: club, people, books and scores.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text

from alembic import command
from bookd.club_history_load import load_club_history, to_half_stars
from bookd.clubs import current_book
from bookd.config import get_settings
from bookd.models import Book, Club, ClubBook, ClubMember, ClubReview, ShelfEntry, User

ALEMBIC_DIR = Path(__file__).resolve().parent.parent / "alembic"
NOON = {
    "2026-03-10": datetime(2026, 3, 10, 12, tzinfo=UTC),
    "2026-04-14": datetime(2026, 4, 14, 12, tzinfo=UTC),
    "2026-05-12": datetime(2026, 5, 12, 12, tzinfo=UTC),
}


@pytest.mark.parametrize(
    ("score", "half_stars"),
    [
        (0, 1),
        (0.5, 1),
        (1, 1),
        (2, 2),
        (2.5, 3),
        (3, 3),
        (6.5, 7),
        (7.5, 8),
        (8.5, 9),
        (9.5, 10),
        (10, 10),
        (11, 10),
    ],
)
def test_to_half_stars(score, half_stars):
    assert to_half_stars(score) == half_stars


def _user(db, handle: str) -> User:
    user = User(
        email=f"{handle}@example.com",
        google_sub=f"sub-{handle}",
        display_name=handle.capitalize(),
        handle=handle,
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def club(db):
    club = Club(name="Club Inventado", invite_token="tok-inventado")
    db.add(club)
    db.flush()
    for i, handle in enumerate(("ana", "beto", "cris")):
        db.add(ClubMember(club_id=club.id, user_id=_user(db, handle).id, is_admin=i == 0))
    _user(db, "dani")  # exists, but is not a member
    db.flush()
    return club


def _data(**overrides) -> dict:
    data = {
        "club": "club inventado",
        "books": [
            {
                "catalog_id": "OLINV1W",
                "title": "El faro de papel",
                "author": "Autora Inventada",
                "cover_url": "https://example.com/1.jpg",
                "year": 1999,
                "session": "2026-03-10",
                "proposed_by": "ana",
                "open": False,
                "scores": {"ana": 7.5, "beto": 2, "cris": None},
            },
            {
                "catalog_id": "OLINV2W",
                "title": "La isla de sal",
                "author": None,
                "cover_url": None,
                "year": None,
                "session": "2026-04-14",
                "proposed_by": "beto",
                "open": False,
                "scores": {"ana": 8.5, "cris": 10},
            },
            {
                "catalog_id": "OLINV3W",
                "title": "Mapa sin norte",
                "author": "Autor Inventado",
                "cover_url": None,
                "year": 2020,
                "session": "2026-05-12",
                "proposed_by": "cris",
                "open": True,
                "scores": {"beto": 9.5},
            },
        ],
    }
    data.update(overrides)
    return data


def _counts(db) -> tuple[int, ...]:
    return tuple(
        db.scalar(select(func.count()).select_from(model))
        for model in (Book, ClubBook, ClubReview, ShelfEntry)
    )


def _handle_id(db, handle: str) -> int:
    return db.scalar(select(User.id).where(User.handle == handle))


def _club_book(db, club, catalog_id: str) -> ClubBook:
    return db.scalar(
        select(ClubBook)
        .join(Book)
        .where(ClubBook.club_id == club.id, Book.open_library_id == catalog_id)
    )


def test_full_load_creates_books_club_books_reviews_and_entries(db, club):
    report = load_club_history(db, _data())

    assert report.created_books == 3
    assert report.created_reviews == 5
    assert report.created_entries == 5
    assert report.skipped == []

    book1 = db.scalar(select(Book).where(Book.open_library_id == "OLINV1W"))
    assert (book1.title, book1.author, book1.cover_url, book1.year) == (
        "El faro de papel",
        "Autora Inventada",
        "https://example.com/1.jpg",
        1999,
    )

    first = _club_book(db, club, "OLINV1W")
    assert first.is_history is True
    assert first.chosen_by_id is None
    assert first.started_at == first.finished_at == NOON["2026-03-10"]
    assert first.proposed_by_id == _handle_id(db, "ana")

    open_book = _club_book(db, club, "OLINV3W")
    assert open_book.is_history is False
    assert open_book.finished_at is None
    assert open_book.started_at == NOON["2026-05-12"]
    assert open_book.proposed_by_id == _handle_id(db, "cris")
    assert current_book(db, club).id == open_book.id

    reviews = {
        (r.club_book.book.open_library_id, r.user.handle): r for r in db.scalars(select(ClubReview))
    }
    assert {k: r.half_stars for k, r in reviews.items()} == {
        ("OLINV1W", "ana"): 8,
        ("OLINV1W", "beto"): 2,
        ("OLINV2W", "ana"): 9,
        ("OLINV2W", "cris"): 10,
        ("OLINV3W", "beto"): 10,
    }
    review = reviews[("OLINV1W", "ana")]
    assert review.late is True  # OLINV1W is a history book
    assert reviews[("OLINV3W", "beto")].late is False  # the open one
    assert review.entered_by_id is None
    assert review.read_at == NOON["2026-03-10"]

    entry = db.scalar(
        select(ShelfEntry).where(
            ShelfEntry.user_id == _handle_id(db, "ana"), ShelfEntry.book_id == book1.id
        )
    )
    assert entry.state == "read"
    assert entry.read_at == NOON["2026-03-10"]
    assert entry.half_stars == 8
    assert entry.imported is True
    assert entry.pending_link is False
    # A null score leaves nothing behind.
    assert (
        db.scalar(
            select(ShelfEntry).where(
                ShelfEntry.user_id == _handle_id(db, "cris"), ShelfEntry.book_id == book1.id
            )
        )
        is None
    )


def test_second_run_adds_nothing(db, club):
    load_club_history(db, _data())
    before = _counts(db)

    report = load_club_history(db, _data())

    assert (report.created_books, report.created_reviews, report.created_entries) == (0, 0, 0)
    assert _counts(db) == before
    assert current_book(db, club).book.open_library_id == "OLINV3W"


def test_existing_personal_entries_open_book_updated_history_untouched(db, club):
    beto = db.scalar(select(User).where(User.handle == "beto"))
    old_read = datetime(2025, 1, 5, tzinfo=UTC)
    entries = {}
    for ol in ("OLINV1W", "OLINV3W"):
        book = Book(open_library_id=ol, title=f"Ya estaba {ol}")
        db.add(book)
        db.flush()
        entries[ol] = ShelfEntry(
            user_id=beto.id, book_id=book.id, state="read", half_stars=5, read_at=old_read
        )
        db.add(entries[ol])
    db.flush()

    report = load_club_history(db, _data())

    assert report.created_books == 1
    assert report.created_entries == 3
    history = entries["OLINV1W"]
    assert (history.half_stars, history.read_at, history.imported) == (5, old_read, False)
    current = entries["OLINV3W"]
    assert current.half_stars == 10
    assert current.read_at == old_read
    # The book row already there is reused as is.
    assert db.scalar(select(Book.title).where(Book.open_library_id == "OLINV1W")) == (
        "Ya estaba OLINV1W"
    )


def test_open_book_marks_a_want_entry_as_read(db, club):
    beto = db.scalar(select(User).where(User.handle == "beto"))
    book = Book(open_library_id="OLINV3W", title="Ya estaba")
    db.add(book)
    db.flush()
    entry = ShelfEntry(user_id=beto.id, book_id=book.id, state="want")
    db.add(entry)
    db.flush()
    load_club_history(db, _data())
    assert (entry.state, entry.half_stars, entry.read_at) == ("read", 10, NOON["2026-05-12"])


def test_existing_club_review_is_replaced(db, club):
    load_club_history(db, _data())
    review = db.scalar(
        select(ClubReview)
        .where(ClubReview.user_id == _handle_id(db, "beto"))
        .join(ClubBook)
        .join(Book)
        .where(Book.open_library_id == "OLINV1W")
    )
    review.half_stars = 6
    review.late = False
    db.flush()

    load_club_history(db, _data())

    db.refresh(review)
    assert (review.half_stars, review.late) == (2, True)


def test_unknown_handles_are_skipped(db, club):
    data = _data()
    data["books"][0]["scores"]["dani"] = 6  # a user, but not a member
    data["books"][0]["scores"]["nadie"] = 4
    data["books"][1]["proposed_by"] = "fantasma"

    report = load_club_history(db, data)

    assert len(report.skipped) == 3
    assert any("dani" in s for s in report.skipped)
    assert any("nadie" in s for s in report.skipped)
    assert any("fantasma" in s for s in report.skipped)
    assert _club_book(db, club, "OLINV2W").proposed_by_id is None
    assert report.created_reviews == 5


def test_two_clubs_with_the_same_name_is_an_error_unless_the_token_is_given(db, club):
    stranger = db.scalar(select(User).where(User.handle == "dani"))
    twin = Club(name=club.name.upper(), invite_token="tok-gemelo")
    db.add(twin)
    db.flush()
    db.add(ClubMember(club_id=twin.id, user_id=stranger.id, is_admin=True))
    db.flush()
    before = _counts(db)
    with pytest.raises(ValueError, match="club_token"):
        load_club_history(db, _data())
    assert _counts(db) == before
    data = _data()
    data["club_token"] = club.invite_token
    report = load_club_history(db, data)
    assert report.club_found and report.created_reviews > 0
    assert (
        db.scalar(select(func.count()).select_from(ClubBook).where(ClubBook.club_id == twin.id))
        == 0
    )


def test_unknown_club_is_reported_as_not_found(db, club):
    assert load_club_history(db, _data(club="Otro Club")).club_found is False


def test_unknown_club_does_nothing(db, club):
    before = _counts(db)

    report = load_club_history(db, _data(club="Otro Club"))

    assert (report.created_books, report.created_reviews, report.created_entries) == (0, 0, 0)
    assert report.skipped == []
    assert _counts(db) == before


def test_two_open_books_raise_before_writing(db, club):
    data = _data()
    data["books"][0]["open"] = True
    before = _counts(db)

    with pytest.raises(ValueError):
        load_club_history(db, data)

    assert _counts(db) == before


def test_history_books_never_become_current(db, club):
    data = _data()
    data["books"] = data["books"][:2]

    load_club_history(db, data)

    assert current_book(db, club) is None


def test_open_book_closes_another_open_window(db, club):
    ana = db.scalar(select(User).where(User.handle == "ana"))
    other = Book(open_library_id="OLINV9W", title="Otro libro inventado")
    db.add(other)
    db.flush()
    window = ClubBook(
        club_id=club.id, book_id=other.id, chosen_by_id=ana.id, started_at=datetime.now(UTC)
    )
    db.add(window)
    db.flush()

    load_club_history(db, _data())

    assert window.finished_at is not None
    assert current_book(db, club).book.open_library_id == "OLINV3W"


def test_reused_open_window_keeps_its_start(db, club):
    ana = db.scalar(select(User).where(User.handle == "ana"))
    book = Book(open_library_id="OLINV3W", title="Mapa sin norte")
    db.add(book)
    db.flush()
    started = datetime(2026, 4, 20, 9, tzinfo=UTC)
    window = ClubBook(club_id=club.id, book_id=book.id, chosen_by_id=ana.id, started_at=started)
    db.add(window)
    db.flush()

    load_club_history(db, _data())

    assert _club_book(db, club, "OLINV3W").id == window.id
    assert window.started_at == started
    assert window.chosen_by_id == ana.id
    assert window.finished_at is None
    assert window.proposed_by_id == _handle_id(db, "cris")


# --- migration 0009 -------------------------------------------------------------------


def _drop_create(server: str, name: str, create: bool) -> None:
    admin = create_engine(server + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'drop database if exists "{name}" with (force)'))
        if create:
            conn.execute(text(f'create database "{name}"'))
    admin.dispose()


@pytest.fixture
def scratch(monkeypatch):
    """A throwaway database that alembic (through get_settings) points at."""
    server, test_db = get_settings().database_url.rsplit("/", 1)
    name = f"{test_db}_history"
    url = f"{server}/{name}"
    _drop_create(server, name, create=True)
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    assert get_settings().database_url.endswith(f"/{name}")
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    engine = create_engine(url)
    try:
        yield cfg, engine
    finally:
        engine.dispose()
        monkeypatch.undo()
        get_settings.cache_clear()
        _drop_create(server, name, create=False)


def _seed_at_0008(engine) -> None:
    with engine.begin() as conn:
        club_id = conn.execute(
            text(
                "insert into clubs (name, invite_token) values ('Club Inventado', 'tok-m')"
                " returning id"
            )
        ).scalar_one()
        for i, handle in enumerate(("ana", "beto", "cris")):
            user_id = conn.execute(
                text(
                    "insert into users (email, google_sub, display_name, handle)"
                    " values (:e, :s, :d, :h) returning id"
                ),
                {"e": f"{handle}@example.com", "s": f"s-{handle}", "d": handle, "h": handle},
            ).scalar_one()
            conn.execute(
                text("insert into club_members (club_id, user_id, is_admin) values (:c, :u, :a)"),
                {"c": club_id, "u": user_id, "a": i == 0},
            )


def _table_counts(engine) -> tuple[int, ...]:
    with engine.connect() as conn:
        return tuple(
            conn.execute(text(f"select count(*) from {t}")).scalar_one()
            for t in ("books", "club_books", "club_reviews", "shelf_entries")
        )


def test_0009_never_loads_anything_any_more(scratch, monkeypatch, tmp_path):
    cfg, engine = scratch
    # The one-off load was done by hand in production; even with a file it must do nothing.
    path = tmp_path / "club-history.json"
    path.write_text(json.dumps(_data()), encoding="utf-8")
    monkeypatch.setenv("CLUB_HISTORY_FILE", str(path))
    command.upgrade(cfg, "0008")
    _seed_at_0008(engine)

    command.upgrade(cfg, "0009")

    assert _table_counts(engine) == (0, 0, 0, 0)
    with engine.connect() as conn:
        assert conn.execute(text("select version_num from alembic_version")).scalar_one() == "0009"


def test_a_blocked_person_is_skipped_like_a_non_member(db, club):
    member = db.scalar(select(ClubMember).where(ClubMember.user_id == _handle_id(db, "beto")))
    member.blocked_at = datetime.now(UTC)
    db.flush()

    report = load_club_history(db, _data())

    assert any("beto is not a member" in s for s in report.skipped)
