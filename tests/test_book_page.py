import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import Book, Follow, ShelfEntry
from bookd.shelf import set_review, set_state

HIT = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    from sqlalchemy import select

    from bookd.models import User

    return db.scalar(select(User).where(User.email == "ana@example.com"))


def test_unknown_book_is_404(client, catalog, ana):
    assert client.get("/libro/OL404W").status_code == 404


def test_book_page_from_catalog_when_not_saved(client, catalog, ana):
    catalog.books = [HIT]
    html = client.get("/libro/OL1W").text
    assert "Rayuela" in html and "Julio Cortázar" in html


def test_book_page_renders_saved_book_when_catalog_down(client, catalog, db, ana):
    save_book(db, HIT)
    catalog.down = True
    assert "Rayuela" in client.get("/libro/OL1W").text


def test_unsaved_book_with_catalog_down_is_503_with_message(client, catalog, ana):
    catalog.down = True
    response = client.get("/libro/OL1W")
    assert response.status_code == 503 and "No pudimos cargar este libro" in response.text


def test_book_page_missing_author_and_cover_shows_placeholders(client, catalog, ana):
    catalog.books = [BookHit("OL2W", "Sin datos", None, None, None)]
    html = client.get("/libro/OL2W").text
    assert "Autor desconocido" in html and "Sin portada" in html


def test_state_change_saves_book_and_returns_buttons_fragment(client, catalog, db, ana):
    catalog.books = [HIT]
    response = client.post(
        "/libro/OL1W/estado", data={"estado": "want"}, headers={"HX-Request": "true"}
    )
    assert response.status_code == 200 and "<html" not in response.text
    entry = db.query(ShelfEntry).one()
    assert (entry.user_id, entry.state) == (ana.id, "want")


def test_state_change_without_htmx_redirects_to_page(client, catalog, ana):
    catalog.books = [HIT]
    response = client.post("/libro/OL1W/estado", data={"estado": "reading"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/libro/OL1W"


def test_invalid_state_is_400_and_none_removes(client, catalog, db, ana):
    catalog.books = [HIT]
    assert client.post("/libro/OL1W/estado", data={"estado": "finished"}).status_code == 400
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    client.post("/libro/OL1W/estado", data={"estado": "none"})
    assert db.query(ShelfEntry).count() == 0


def test_review_sheet_only_when_requested_and_read(client, catalog, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "want"})
    assert 'name="half_stars"' not in client.get("/libro/OL1W?resenar=1").text
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    assert 'name="half_stars"' not in client.get("/libro/OL1W").text
    html = client.get("/libro/OL1W?resenar=1").text
    assert 'class="sheet"' in html and "<textarea" in html


def test_sheet_has_ten_half_star_radios_and_a_clear_option(client, catalog, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    html = client.get("/libro/OL1W?resenar=1").text
    for n in range(1, 11):
        assert f'name="half_stars" value="{n}"' in html
    assert 'name="half_stars" value="" checked' in html


def test_sheet_preselects_saved_rating_and_review(client, catalog, db, ana):
    save_book(db, HIT)
    book = db.query(Book).one()
    set_state(db, ana, book, "read")
    set_review(db, ana, book, 9, "Lo amé")
    html = client.get("/libro/OL1W?resenar=1").text
    assert 'name="half_stars" value="9" checked' in html and "Lo amé" in html


def test_read_state_without_sheet_shows_saved_review_card(client, catalog, db, ana):
    save_book(db, HIT)
    book = db.query(Book).one()
    set_state(db, ana, book, "read")
    set_review(db, ana, book, 9, "Lo amé")
    html = client.get("/libro/OL1W").text
    assert "Lo amé" in html and "★★★★½" in html and 'class="sheet"' not in html
    assert "/libro/OL1W?resenar=1" in html


def test_choosing_read_opens_the_sheet_with_and_without_htmx(client, catalog, ana):
    catalog.books = [HIT]
    plain = client.post("/libro/OL1W/estado", data={"estado": "read"}, follow_redirects=False)
    assert plain.headers["location"] == "/libro/OL1W?resenar=1"
    other = client.post("/libro/OL1W/estado", data={"estado": "want"}, follow_redirects=False)
    assert other.headers["location"] == "/libro/OL1W"
    fragment = client.post(
        "/libro/OL1W/estado", data={"estado": "read"}, headers={"HX-Request": "true"}
    ).text
    assert 'class="sheet"' in fragment and "<html" not in fragment
    fragment = client.post(
        "/libro/OL1W/estado", data={"estado": "want"}, headers={"HX-Request": "true"}
    ).text
    assert 'class="sheet"' not in fragment


def test_review_post_saves_and_page_shows_it(client, catalog, db, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    response = client.post(
        "/libro/OL1W/resena",
        data={"half_stars": "9", "texto": "Me encantó"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    entry = db.query(ShelfEntry).one()
    assert (entry.half_stars, entry.review) == (9, "Me encantó")


def test_review_post_without_read_state_is_400(client, catalog, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "want"})
    assert client.post("/libro/OL1W/resena", data={"half_stars": "9"}).status_code == 400


def test_review_text_is_escaped(client, catalog, db, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    client.post(
        "/libro/OL1W/resena", data={"half_stars": "8", "texto": "<script>alert(1)</script>"}
    )
    html = client.get("/libro/OL1W").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_book_page_shows_reviews_from_followed_people_only(client, catalog, db, ana):
    catalog.books = [HIT]
    book = save_book(db, HIT)
    friend = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    stranger = upsert_google_user(db, "s3", "pedro@example.com", "Pedro")
    for person, text in ((friend, "Reseña de Leo"), (stranger, "Reseña de Pedro")):
        set_state(db, person, book, "read")
        set_review(db, person, book, 8, text)
    db.add(Follow(follower_id=ana.id, followee_id=friend.id))
    db.flush()
    html = client.get("/libro/OL1W").text
    assert "Reseña de Leo" in html and "Reseña de Pedro" not in html
