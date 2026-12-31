import pytest
from sqlalchemy import select

from bookd.catalog import BookHit, save_book
from bookd.clubs import create_club
from bookd.models import User


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def back_href(html: str) -> str | None:
    import re

    found = re.search(r'<a class="back" href="([^"]*)"', html)
    return found.group(1) if found else None


def test_book_page_goes_back_to_search(client, db, ana):
    save_book(db, BookHit("OL1W", "Rayuela", None, None, None))
    assert back_href(client.get("/libro/OL1W").text) == "/buscar"


def test_other_profile_goes_back_to_search(client, db, ana):
    from bookd.auth import upsert_google_user

    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    assert back_href(client.get(f"/u/{leo.handle}").text) == "/buscar"


def test_club_page_goes_back_to_club_list(client, db, ana):
    club = create_club(db, ana, "Jueves")
    db.commit()
    html = client.get(f"/club/{club.id}").text
    assert 'href="/club">‹ Mis clubes</a>' in html


@pytest.mark.parametrize("path", ["/importar", "/importar/pendientes"])
def test_import_pages_go_back_to_profile(client, ana, path):
    assert back_href(client.get(path).text) == "/perfil"


def test_privacy_page_goes_back_home(client):
    assert back_href(client.get("/privacidad").text) == "/"


@pytest.mark.parametrize("path", ["/", "/buscar", "/club", "/perfil"])
def test_tab_pages_have_no_back_button(client, ana, path):
    assert back_href(client.get(path, follow_redirects=True).text) is None


def test_back_button_is_an_accessible_link_with_an_icon(client, db, ana):
    save_book(db, BookHit("OL1W", "Rayuela", None, None, None))
    html = client.get("/libro/OL1W").text
    assert 'aria-label="Volver"' in html and "arrow-left.svg" in html
