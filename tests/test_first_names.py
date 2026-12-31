from sqlalchemy import select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.club_reviews import save_club_review
from bookd.clubs import create_club, designate_book, join_club
from bookd.models import User
from bookd.shelf import set_review, set_state
from bookd.social import follow

BOOK = BookHit("OL5W", "Dune", "Frank Herbert", None, 1965)


def me(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def test_first_name_property():
    assert User(display_name="Leo Pérez Gómez").first_name == "Leo"
    assert User(display_name="  Marta  ").first_name == "Marta"
    assert User(display_name="").first_name == ""


def test_profile_shows_first_name_only(client, db):
    me(client, db)
    leo = upsert_google_user(db, "s-fn1", "leo@example.com", "Leo Pérez Gómez")
    html = client.get(f"/u/{leo.handle}").text
    assert "<h1>Leo</h1>" in html and "Pérez" not in html and "Gómez" not in html


def test_own_profile_and_title_use_first_name(client, db):
    client.get("/test/login", params={"email": "own@example.com", "name": "Gaspar Rivollier"})
    html = client.get("/perfil").text
    assert "<h1>Gaspar</h1>" in html and "Rivollier" not in html


def test_feed_and_book_reviews_show_first_name_only(client, db):
    ana = me(client, db)
    leo = upsert_google_user(db, "s-fn2", "leo2@example.com", "Leo Pérez")
    follow(db, ana, leo)
    book = save_book(db, BOOK)
    set_state(db, leo, book, "read")
    set_review(db, leo, book, 8, "Bueno")
    assert "Pérez" not in client.get("/").text
    page = client.get("/libro/OL5W").text
    assert "Leo" in page and "Pérez" not in page


def test_club_pages_show_first_name_only(client, db):
    ana = me(client, db)
    ana.display_name = "Ana Gutiérrez"
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s-fn3", "leo3@example.com", "Leo Pérez")
    join_club(db, leo, club.invite_token)
    cb = designate_book(db, ana, club, save_book(db, BOOK), proposed_by=ana)
    save_club_review(db, leo, club, cb, 8, "ok")
    html = client.get(f"/club/{club.id}").text
    assert "Propuesto por Ana" in html and "Gutiérrez" not in html and "Pérez" not in html
    assert ">Leo</strong>" in html


def test_people_search_lists_first_name_but_still_matches_full_name(client, db):
    me(client, db)
    upsert_google_user(db, "s-fn4", "leo4@example.com", "Leo Pérez")
    html = client.get("/buscar", params={"q": "pérez"}).text
    assert 'class="title"' in html and ">Leo</a>" in html and "Pérez" not in html
