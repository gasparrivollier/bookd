import re

import pytest
from sqlalchemy import select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import ShelfEntry, User
from bookd.shelf import book_stats, set_favorite, set_review, set_state

HIT = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def read(db, user, book, stars=None):
    set_state(db, user, book, "read")
    if stars:
        set_review(db, user, book, stars, None)


def test_book_stats_average_count_and_hearts(db, ana):
    book = save_book(db, HIT)
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    mia = upsert_google_user(db, "s3", "mia@example.com", "Mia")
    read(db, ana, book, 10)
    read(db, leo, book, 7)
    read(db, mia, book)  # read but not rated: does not count
    set_favorite(db, ana, book, True)
    set_favorite(db, mia, book, True)
    stats = book_stats(db, book)
    assert (stats.average, stats.raters) == (4.25, 2)


def test_book_stats_empty(db, ana):
    stats = book_stats(db, save_book(db, HIT))
    assert (stats.average, stats.raters) == (None, 0)


def test_book_page_shows_average_with_number_of_users_in_parentheses(client, db, ana):
    book = save_book(db, HIT)
    read(db, ana, book, 10)
    read(db, upsert_google_user(db, "s2", "leo@example.com", "Leo"), book, 8)
    html = client.get("/libro/OL1W").text
    assert "4.5" in html and "(2)" in html


def test_book_page_without_ratings_has_no_average(client, db, ana):
    save_book(db, HIT)
    html = client.get("/libro/OL1W").text
    assert "general-rating" not in html


def test_heart_requires_a_shelf_entry(client, db, ana):
    save_book(db, HIT)
    response = client.post("/libro/OL1W/favorito", follow_redirects=False)
    assert response.status_code == 400


def test_heart_toggles_and_hx_returns_the_fragment(client, db, ana):
    book = save_book(db, HIT)
    set_state(db, ana, book, "want")
    on = client.post("/libro/OL1W/favorito", headers={"HX-Request": "true"})
    assert on.status_code == 200 and 'aria-pressed="true"' in on.text and "<html" not in on.text
    entry = db.scalar(select(ShelfEntry).where(ShelfEntry.user_id == ana.id))
    db.refresh(entry)
    assert entry.favorite is True
    client.post("/libro/OL1W/favorito", headers={"HX-Request": "true"})
    db.refresh(entry)
    assert entry.favorite is False


def test_heart_without_htmx_redirects_back_to_the_book(client, db, ana):
    set_state(db, ana, save_book(db, HIT), "read")
    response = client.post("/libro/OL1W/favorito", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/libro/OL1W"


def test_set_favorite_needs_an_entry(db, ana):
    with pytest.raises(ValueError):
        set_favorite(db, ana, save_book(db, HIT), True)


def test_favorite_button_only_shows_when_the_book_is_on_the_shelf(client, db, ana):
    book = save_book(db, HIT)
    assert "/favorito" not in client.get("/libro/OL1W").text
    set_state(db, ana, book, "want")
    assert "/libro/OL1W/favorito" in client.get("/libro/OL1W").text


def test_profile_tile_shows_heart_and_filter_keeps_only_favorites(client, db, ana):
    a = save_book(db, HIT)
    b = save_book(db, BookHit("OL2W", "Pedro Páramo", None, None, None))
    set_state(db, ana, a, "read")
    set_state(db, ana, b, "read")
    set_favorite(db, ana, a, True)
    html = client.get("/perfil", params={"estado": "read"}).text
    assert len(re.findall(r'class="fav-badge"', html)) == 1
    only = client.get("/perfil", params={"estado": "read", "favoritos": "1"}).text
    assert "Rayuela" in only and "Pedro Páramo" not in only
    assert "1 de 2" in only


def test_tile_shows_general_rating_with_users_when_sorting_by_it(client, db, ana):
    book = save_book(db, HIT)
    read(db, ana, book, 8)
    read(db, upsert_google_user(db, "s2", "leo@example.com", "Leo"), book, 10)
    html = client.get("/perfil", params={"estado": "read", "orden": "general"}).text
    assert "4.5 (2)" in html
    assert "4.5 (2)" not in client.get("/perfil", params={"estado": "read"}).text


def test_avg_stars_rounds_half_up_to_one_decimal():
    from bookd.templating import avg_stars

    assert [avg_stars(v) for v in (4.25, 4.0, 3.74, None)] == ["4.3", "4.0", "3.7", ""]
