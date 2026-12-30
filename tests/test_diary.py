import re
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.diary import diary, group_by_month
from bookd.models import PastRead, ShelfEntry, User
from bookd.shelf import set_review, set_state


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def when(y, m, d):
    return datetime(y, m, d, 12, tzinfo=UTC)


def read(db, user, n, title, author, day, stars=None):
    book = save_book(db, BookHit(f"OL{n}W", title, author, None, None))
    entry = set_state(db, user, book, "read")
    if stars:
        set_review(db, user, book, stars, None)
    entry.read_at = day
    db.flush()
    return entry


@pytest.fixture
def shelf(db, ana):
    read(db, ana, 1, "Rayuela", "Julio Cortázar", when(2026, 12, 8), 10)
    again = read(db, ana, 2, "Pedro Páramo", "Juan Rulfo", when(2026, 12, 29), 4)
    again.past_reads.append(PastRead(read_at=when(2026, 3, 2), half_stars=8, review=None))
    read(db, ana, 3, "Ficciones", "Jorge Luis Borges", when(2025, 11, 20))
    want = save_book(db, BookHit("OL4W", "Zama", "Antonio Di Benedetto", None, None))
    set_state(db, ana, want, "want")
    db.flush()


def test_diary_lists_every_read_newest_first_including_rereads(db, ana, shelf):
    rows = diary(db, ana)
    assert [(r.book.title, r.read_at.day, r.read_at.month) for r in rows] == [
        ("Pedro Páramo", 29, 12),
        ("Rayuela", 8, 12),
        ("Pedro Páramo", 2, 3),
        ("Ficciones", 20, 11),
    ]
    assert [r.is_reread for r in rows] == [False, False, True, False]
    assert rows[2].half_stars == 8 and rows[0].half_stars == 4  # each read keeps its own rating


def test_diary_skips_books_that_are_not_read(db, ana, shelf):
    assert "Zama" not in [r.book.title for r in diary(db, ana)]


def test_diary_marks_the_heart_only_on_the_latest_read(db, ana, shelf):
    for e in db.scalars(select(ShelfEntry).where(ShelfEntry.user_id == ana.id)):
        if e.book.title == "Pedro Páramo":
            e.favorite = True
    db.flush()
    rows = [r for r in diary(db, ana) if r.book.title == "Pedro Páramo"]
    assert [r.favorite for r in rows] == [True, False]


def test_group_by_month_in_spanish(db, ana, shelf):
    groups = group_by_month(diary(db, ana))
    assert [(label, len(rows)) for label, rows in groups] == [
        ("Diciembre 2026", 2),
        ("Marzo 2026", 1),
        ("Noviembre 2025", 1),
    ]


def test_diary_tab_page(client, db, ana, shelf):
    html = client.get("/perfil", params={"estado": "diario"}).text
    assert 'href="?estado=diario"' in html and ">Diario<" in html
    assert html.index("Diciembre 2026") < html.index("Marzo 2026") < html.index("Noviembre 2025")
    assert re.search(r'<span class="day">29</span>', html) and "Julio Cortázar" in html
    assert 'href="/libro/OL1W"' in html and "★★★★★" in html
    assert "Zama" not in html
    assert 'class="shelf-bar"' not in html  # the sort/filter bar belongs to the shelf tabs


def test_diary_marks_rereads(client, db, ana, shelf):
    html = client.get("/perfil", params={"estado": "diario"}).text
    assert html.count("Relectura") == 1


def test_diary_empty_state(client, db, ana):
    assert (
        "Todavía no hay lecturas en el diario"
        in client.get("/perfil", params={"estado": "diario"}).text
    )


def test_diary_of_another_reader(client, db, ana, shelf):
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    read(db, leo, 9, "Zama", "Antonio Di Benedetto", when(2026, 5, 5), 6)
    html = client.get(f"/u/{leo.handle}", params={"estado": "diario"}).text
    assert "Zama" in html and "Rayuela" not in html and "Mayo 2026" in html


def test_other_tabs_still_work_with_the_new_tab(client, db, ana, shelf):
    html = client.get("/perfil", params={"estado": "read"}).text
    assert "Rayuela" in html and 'class="shelf-bar"' in html
    assert client.get("/perfil", params={"estado": "nada"}).status_code == 200
