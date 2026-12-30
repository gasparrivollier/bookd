import pytest
from sqlalchemy import func, select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.clubs import create_club, join_club, set_current_book
from bookd.models import ClubMember, User

RAYUELA = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)


def sign_in(client, db, email, name) -> User:
    client.get("/test/login", params={"email": email, "name": name})
    return db.scalar(select(User).where(User.email == email))


@pytest.fixture
def ana(client, db):
    return sign_in(client, db, "ana@example.com", "Ana")


def member_count(db, club):
    return db.scalar(
        select(func.count()).select_from(ClubMember).where(ClubMember.club_id == club.id)
    )


def test_club_tab_empty_state_offers_create(client, ana):
    html = client.get("/club").text
    assert "Crear un club" in html and 'name="nombre"' in html
    assert html.count('aria-current="page"') == 1


def test_create_club_route_then_admin_controls(client, db, ana):
    response = client.post("/club/nuevo", data={"nombre": "Jueves"}, follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"]).text
    assert "Jueves" in page and "Cambiar libro" in page and "/club/unirse/" in page


def test_club_tab_with_one_club_goes_to_it_and_with_two_lists_them(client, db, ana):
    first = create_club(db, ana, "Uno")
    assert client.get("/club", follow_redirects=False).headers["location"] == f"/club/{first.id}"
    create_club(db, ana, "Dos")
    html = client.get("/club").text
    assert "Uno" in html and "Dos" in html


def test_non_member_gets_404(client, db, ana):
    other = upsert_google_user(db, "s9", "x@example.com", "X")
    club = create_club(db, other, "Privado")
    assert client.get(f"/club/{club.id}").status_code == 404


def test_non_admin_does_not_see_change_book_and_post_is_403(client, db, ana, catalog):
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    join_club(db, ana, club.invite_token)
    catalog.books = [RAYUELA]
    html = client.get(f"/club/{club.id}").text
    assert "Cambiar libro" not in html and "/club/unirse/" not in html
    response = client.post(f"/club/{club.id}/libro", data={"ol_id": "OL1W"})
    assert response.status_code == 403


def test_join_link_twice_keeps_one_membership(client, db, ana):
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    for _ in range(2):
        response = client.get(f"/club/unirse/{club.invite_token}", follow_redirects=False)
        assert response.status_code == 303
    assert member_count(db, club) == 2


def test_join_link_unknown_token_404(client, ana):
    assert client.get("/club/unirse/nope").status_code == 404


def test_join_link_signed_out_joins_after_login(client, db):
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    response = client.get(f"/club/unirse/{club.invite_token}", follow_redirects=False)
    assert response.headers["location"] == "/ingresar"
    login = client.get(
        "/test/login", params={"email": "leo@example.com", "name": "Leo"}, follow_redirects=False
    )
    assert login.headers["location"] == f"/club/{club.id}"
    assert member_count(db, club) == 2


def test_admin_picks_book_member_reviews_and_progress_updates(client, db, ana, catalog):
    catalog.books = [RAYUELA]
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    search = client.get(f"/club/{club.id}", params={"q": "rayuela"}).text
    assert "Rayuela" in search and 'name="ol_id"' in search
    assert (
        client.post(
            f"/club/{club.id}/libro", data={"ol_id": "OL1W"}, follow_redirects=False
        ).status_code
        == 303
    )
    page = client.get(f"/club/{club.id}").text
    assert "Rayuela" in page and "0 de 2 reseñas" in page and "elegido por" in page
    client.post(f"/club/{club.id}/resena", data={"half_stars": "9", "texto": "<b>Genial</b>"})
    page = client.get(f"/club/{club.id}").text
    assert "1 de 2 reseñas" in page and "&lt;b&gt;Genial&lt;/b&gt;" in page


def test_club_review_without_book_is_400(client, db, ana):
    club = create_club(db, ana, "Jueves")
    assert client.post(f"/club/{club.id}/resena", data={"half_stars": "9"}).status_code == 400


def test_history_lists_past_books(client, db, ana, catalog):
    club = create_club(db, ana, "Jueves")
    set_current_book(db, ana, club, save_book(db, RAYUELA))
    set_current_book(
        db, ana, club, save_book(db, BookHit("OL2W", "Pedro Páramo", None, None, None))
    )
    page = client.get(f"/club/{club.id}").text
    assert "Ya leídos" in page and "Rayuela" in page


def test_club_review_sheet_uses_half_star_radios_and_keeps_saved_values(client, db, ana):
    club = create_club(db, ana, "Jueves")
    set_current_book(db, ana, club, save_book(db, RAYUELA))
    sheet = client.get(f"/club/{club.id}?resenar=1").text
    for n in range(1, 11):
        assert f'name="half_stars" value="{n}"' in sheet
    client.post(f"/club/{club.id}/resena", data={"half_stars": "7", "texto": "Mmm"})
    page = client.get(f"/club/{club.id}").text
    assert "Mmm" in page and "Editar mi reseña" in page
    sheet = client.get(f"/club/{club.id}?resenar=1").text
    assert 'name="half_stars" value="7" checked' in sheet and "Mmm" in sheet


def test_club_list_empty_state_offers_create_form(client, ana):
    html = client.get("/club").text
    assert "Todavía no estás en un club" in html and 'action="/club/nuevo"' in html


def test_club_page_shows_current_book_header(client, db, ana):
    club = create_club(db, ana, "Jueves")
    set_current_book(db, ana, club, save_book(db, RAYUELA))
    assert "Leyendo ahora" in client.get(f"/club/{club.id}").text
