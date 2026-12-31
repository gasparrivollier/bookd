import re

import pytest
from sqlalchemy import select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import ShelfEntry, User
from bookd.shelf import book_stats, set_review, set_state

HIT = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def read(db, user, book, stars=None):
    set_state(db, user, book, "read")
    if stars:
        set_review(db, user, book, stars, None)


def test_book_stats_average_and_count_only_rated_reads(db, ana):
    book = save_book(db, HIT)
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    mia = upsert_google_user(db, "s3", "mia@example.com", "Mia")
    read(db, ana, book, 10)
    read(db, leo, book, 7)
    read(db, mia, book)  # read but not rated: does not count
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


def test_book_page_shows_the_exact_average_not_a_rounded_one(client, db, ana):
    book = save_book(db, HIT)
    read(db, ana, book, 9)
    read(db, upsert_google_user(db, "s2", "leo@example.com", "Leo"), book, 8)
    assert "4.25" in client.get("/libro/OL1W").text  # 4.25 stars, not 4.3


def test_book_page_without_ratings_has_no_average(client, db, ana):
    save_book(db, HIT)
    assert "general-rating" not in client.get("/libro/OL1W").text


def entry_of(db, user):
    entry = db.scalar(select(ShelfEntry).where(ShelfEntry.user_id == user.id))
    db.refresh(entry)
    return entry


def test_heart_lives_in_the_review_sheet_next_to_the_stars(client, db, ana):
    set_state(db, ana, save_book(db, HIT), "read")
    html = client.get("/libro/OL1W", params={"resenar": "1"}).text
    assert 'name="favorito"' in html
    assert (
        html.index('name="half_stars"') < html.index('name="favorito"') < html.index('name="texto"')
    )


def test_there_is_no_separate_favorite_button_or_route(client, db, ana):
    set_state(db, ana, save_book(db, HIT), "read")
    assert "/favorito" not in client.get("/libro/OL1W").text
    assert client.post("/libro/OL1W/favorito").status_code in (404, 405)


def test_saving_the_review_stores_the_heart(client, db, ana):
    set_state(db, ana, save_book(db, HIT), "read")
    client.post("/libro/OL1W/resena", data={"half_stars": "9", "favorito": "1"})
    assert entry_of(db, ana).favorite is True
    page = client.get("/libro/OL1W").text
    assert 'class="fav-mark"' in page
    client.post("/libro/OL1W/resena", data={"half_stars": "9"})  # heart unchecked
    assert entry_of(db, ana).favorite is False
    assert 'class="fav-mark"' not in client.get("/libro/OL1W").text


def test_sheet_remembers_the_heart(client, db, ana):
    set_state(db, ana, save_book(db, HIT), "read")
    client.post("/libro/OL1W/resena", data={"favorito": "1"})
    html = client.get("/libro/OL1W", params={"resenar": "1"}).text
    assert re.search(r'name="favorito" value="1"\s*checked', html)


def test_set_review_leaves_the_heart_alone_when_not_given(db, ana):
    book = save_book(db, HIT)
    set_state(db, ana, book, "read")
    set_review(db, ana, book, 8, None, favorite=True)
    set_review(db, ana, book, 6, None)
    assert entry_of(db, ana).favorite is True


def test_profile_tile_shows_heart_and_filter_keeps_only_favorites(client, db, ana):
    a = save_book(db, HIT)
    b = save_book(db, BookHit("OL2W", "Pedro Páramo", None, None, None))
    set_state(db, ana, a, "read")
    set_state(db, ana, b, "read")
    db.query(ShelfEntry).filter_by(user_id=ana.id, book_id=a.id).one().favorite = True
    db.flush()
    html = client.get("/perfil", params={"estado": "read"}).text
    assert len(re.findall(r'class="fav-inline"', html)) == 1 and "fav-badge" not in html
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


def test_cover_hue_is_stable_and_spread_over_the_wheel():
    from bookd.templating import cover_hue

    assert cover_hue("Rayuela") == cover_hue("Rayuela")
    assert all(0 <= cover_hue(t) < 360 for t in ("", "a", "Rayuela", "Cien años de soledad"))
    assert len({cover_hue(f"Libro {n}") for n in range(30)}) > 10


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (None, "—"),
        (4.0, "4.0"),
        (4.5, "4.5"),
        (4.25, "4.25"),
        (13 / 3, "4.33"),
        (3.666, "3.67"),
        (4.001, "4.0"),
        (3.0049, "3.0"),
        (0.5, "0.5"),
    ],
)
def test_average_is_shown_exactly_with_one_or_two_decimals(value, shown):
    from bookd.templating import format_average

    assert format_average(value) == shown


def test_avg_stars_filter_is_the_exact_formatter():
    from bookd.templating import avg_stars, format_average

    assert avg_stars is format_average or avg_stars(4.25) == format_average(4.25) == "4.25"


def heart(db, user, book):
    db.query(ShelfEntry).filter_by(user_id=user.id, book_id=book.id).one().favorite = True
    db.flush()


def test_read_tile_puts_the_heart_to_the_right_of_the_stars(client, db, ana):
    book = save_book(db, HIT)
    read(db, ana, book, 9)
    heart(db, ana, book)
    html = client.get("/perfil", params={"estado": "read"}).text
    bar = re.search(r'<span class="rate"[^>]*>(.*?)</span>\s*</span>', html, re.S)
    assert bar and "★★★★½" in bar.group(1)
    assert bar.group(1).index("★★★★½") < bar.group(1).index("fav-inline")


def test_unrated_favorite_still_shows_in_the_bar(client, db, ana):
    book = save_book(db, HIT)
    read(db, ana, book)
    heart(db, ana, book)
    html = client.get("/perfil", params={"estado": "read"}).text
    assert 'class="fav-inline"' in html


def test_other_tabs_keep_the_corner_heart(client, db, ana):
    book = save_book(db, HIT)
    set_state(db, ana, book, "want")
    heart(db, ana, book)
    html = client.get("/perfil", params={"estado": "want"}).text
    assert 'class="fav-badge"' in html and "fav-inline" not in html


def test_corner_heart_shows_when_the_bar_shows_the_general_rating(client, db, ana):
    book = save_book(db, HIT)
    read(db, ana, book, 9)
    heart(db, ana, book)
    html = client.get("/perfil", params={"estado": "read", "orden": "general"}).text
    assert 'class="fav-badge"' in html and "fav-inline" not in html


def test_followed_reviews_show_the_heart_after_the_stars(client, db, ana):
    from bookd.social import follow

    book = save_book(db, HIT)
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    read(db, leo, book, 8)
    heart(db, leo, book)
    follow(db, ana, leo)
    html = client.get("/libro/OL1W").text
    assert html.index("★★★★") < html.index("fav-inline")


def test_a_book_without_cover_gets_a_generated_one_with_title_and_author(client, db, ana, catalog):
    catalog.books = [BookHit("OL7W", "Libro sin tapa", "Autora Inventada", None, 2001)]
    html = client.get("/buscar", params={"q": "sin tapa"}).text
    assert 'class="cover placeholder"' in html and "--h:" in html
    assert "Libro sin tapa" in html and "Autora Inventada" in html
