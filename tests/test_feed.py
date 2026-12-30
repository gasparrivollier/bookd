from datetime import UTC, datetime, timedelta

import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.shelf import remove_entry, set_review, set_state
from bookd.social import feed, follow
from bookd.templating import ago


@pytest.fixture
def ana(db):
    return upsert_google_user(db, "s1", "ana@example.com", "Ana")


@pytest.fixture
def leo(db, ana):
    user = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    follow(db, ana, user)
    return user


def book(db, n=1):
    return save_book(db, BookHit(f"OL{n}W", f"Libro {n}", None, None, None))


def test_feed_only_followed_users(db, ana, leo):
    stranger = upsert_google_user(db, "s3", "p@example.com", "Pedro")
    set_state(db, stranger, book(db), "read")
    set_state(db, leo, book(db, 2), "read")
    assert [(i.user.id, i.book.title) for i in feed(db, ana)] == [(leo.id, "Libro 2")]


def test_feed_excludes_reading(db, ana, leo):
    set_state(db, leo, book(db), "reading")
    assert feed(db, ana) == []


def test_feed_kinds_and_rating(db, ana, leo):
    set_state(db, leo, book(db, 1), "read")
    set_review(db, leo, book(db, 1), 9, None)
    set_state(db, leo, book(db, 2), "want")
    items = {i.book.title: i for i in feed(db, ana)}
    assert (items["Libro 1"].kind, items["Libro 1"].half_stars) == ("finished", 9)
    assert (items["Libro 2"].kind, items["Libro 2"].half_stars) == ("want", None)


def test_feed_orders_newest_first(db, ana, leo):
    old = set_state(db, leo, book(db, 1), "read")
    new = set_state(db, leo, book(db, 2), "want")
    old.read_at = datetime.now(UTC) - timedelta(days=2)
    new.want_at = datetime.now(UTC) - timedelta(hours=1)
    db.flush()
    assert [i.book.title for i in feed(db, ana)] == ["Libro 2", "Libro 1"]


def test_flip_read_want_read_gives_one_item_each_time(db, ana, leo):
    b = book(db)
    for state, kind in (("read", "finished"), ("want", "want"), ("read", "finished")):
        set_state(db, leo, b, state)
        assert [i.kind for i in feed(db, ana)] == [kind]


def test_removed_from_shelf_disappears_from_feed(db, ana, leo):
    b = book(db)
    set_state(db, leo, b, "read")
    remove_entry(db, leo, b)
    assert feed(db, ana) == []


def test_feed_respects_limit(db, ana, leo):
    for n in range(1, 6):
        set_state(db, leo, book(db, n), "want")
    assert len(feed(db, ana, limit=3)) == 3


def test_empty_feed_shows_find_people_button(client):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    html = client.get("/").text
    assert "Buscá gente para seguir" in html and 'href="/buscar"' in html


def test_home_renders_items(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    from sqlalchemy import select

    from bookd.models import User

    me = db.scalar(select(User).where(User.email == "ana@example.com"))
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    follow(db, me, leo)
    b = book(db, 1)
    set_state(db, leo, b, "read")
    set_review(db, leo, b, 9, None)
    set_state(db, leo, book(db, 2), "want")
    html = client.get("/").text
    assert "terminó" in html and "a su estantería" in html and "agregó" in html
    assert "★" not in html and 'class="av"' not in html
    assert 'href="/libro/OL1W"' in html and 'href="/libro/OL2W"' in html
    body = html.split("<main>")[1].split("</main>")[0]
    assert "hace" not in body and "ayer" not in body


def test_home_long_title_without_cover_still_renders(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    from sqlalchemy import select

    from bookd.models import User

    me = db.scalar(select(User).where(User.email == "ana@example.com"))
    leo = upsert_google_user(db, "s9", "leo9@example.com", "Leo")
    follow(db, me, leo)
    long_book = save_book(db, BookHit("OL99W", "Z" * 200, None, None, None))
    set_state(db, leo, long_book, "want")
    assert "Z" * 200 in client.get("/").text


@pytest.mark.parametrize(
    "delta,expected",
    [
        (timedelta(seconds=10), "ahora"),
        (timedelta(minutes=5), "hace 5 min"),
        (timedelta(hours=2), "hace 2 h"),
        (timedelta(hours=30), "ayer"),
        (timedelta(days=4), "hace 4 d"),
    ],
)
def test_ago(delta, expected):
    assert ago(datetime.now(UTC) - delta) == expected
