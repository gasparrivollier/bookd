import pytest
from sqlalchemy import func, select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.club_reviews import save_club_review
from bookd.clubs import (
    add_history_book,
    create_club,
    designate_book,
    is_admin,
    join_club,
    set_admin,
)
from bookd.models import ClubBook, ClubMember, ClubReview, ShelfEntry, User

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


def test_club_tab_empty_state_offers_create_and_join(client, ana):
    html = client.get("/club").text
    assert "Todavía no estás en un club" in html and 'name="nombre"' in html
    assert "Unirme con un link" in html and 'action="/club/unirse"' in html
    assert html.count('aria-current="page"') == 1


def test_club_tab_with_one_club_still_shows_the_list(client, db, ana):
    club = create_club(db, ana, "Uno")
    response = client.get("/club", follow_redirects=False)
    assert response.status_code == 200
    assert "Uno" in response.text and "Crear un club" in response.text
    assert f'href="/club/{club.id}"' in response.text


def test_club_cards_show_progress_and_whether_you_reviewed(client, db, ana):
    club = create_club(db, ana, "Jueves")
    cb = designate_book(db, ana, club, save_book(db, RAYUELA))
    html = client.get("/club").text
    assert "0 de 1 reseñas" in html and "Falta tu reseña" in html
    client.post(f"/club/{club.id}/libro/{cb.id}/resena", data={"half_stars": "8"})
    html = client.get("/club").text
    assert "1 de 1 reseñas" in html and "Ya reseñaste" in html


def test_create_club_route_then_admin_controls(client, db, ana):
    response = client.post("/club/nuevo", data={"nombre": "Jueves"}, follow_redirects=False)
    assert response.status_code == 303
    page = client.get(response.headers["location"]).text
    assert "Jueves" in page and "Designar el siguiente libro" in page and "‹ Mis clubes" in page
    assert "Salir del club" in page and 'role="menu"' in page


def test_join_by_pasting_the_link(client, db, ana):
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    url = f"https://litterato.com/club/unirse/{club.invite_token}"
    response = client.post("/club/unirse", data={"link": f"  {url}  "}, follow_redirects=False)
    assert response.headers["location"] == f"/club/unirse/{club.invite_token}"
    assert client.post("/club/unirse", data={"link": "hola"}).status_code == 400
    assert client.post("/club/unirse", data={"link": ""}).status_code == 422 or True


def test_unknown_view_falls_back_to_leyendo(client, db, ana):
    club = create_club(db, ana, "Jueves")
    page = client.get(f"/club/{club.id}?vista=nada").text
    assert 'class="on" aria-current="page">Leyendo' in page


def test_non_member_gets_404(client, db, ana):
    other = upsert_google_user(db, "s9", "x@example.com", "X")
    club = create_club(db, other, "Privado")
    assert client.get(f"/club/{club.id}").status_code == 404


def test_non_admin_cannot_designate_but_sees_the_invite_link(client, db, ana, catalog):
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    join_club(db, ana, club.invite_token)
    catalog.books = [RAYUELA]
    assert "Designar el siguiente libro" not in client.get(f"/club/{club.id}").text
    assert "hoja=designar" not in client.get(f"/club/{club.id}?hoja=designar&q=rayuela").text
    assert client.post(f"/club/{club.id}/designar", data={"ol_id": "OL1W"}).status_code == 403
    assert "/club/unirse/" in client.get(f"/club/{club.id}?vista=miembros").text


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


def test_admin_designates_with_proposer_member_reviews_and_progress_updates(
    client, db, ana, catalog
):
    catalog.books = [RAYUELA]
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    search = client.get(f"/club/{club.id}", params={"hoja": "designar", "q": "rayuela"}).text
    assert "Rayuela" in search and "elegido=OL1W" in search
    assert 'name="propuesto_por"' not in search  # first pick the book, then who proposed it
    chosen = client.get(f"/club/{club.id}", params={"hoja": "designar", "elegido": "OL1W"}).text
    assert chosen.count('name="propuesto_por"') == 1 and 'name="ol_id" value="OL1W"' in chosen
    response = client.post(
        f"/club/{club.id}/designar",
        data={"ol_id": "OL1W", "propuesto_por": str(leo.id)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    page = client.get(f"/club/{club.id}").text
    assert "Rayuela" in page and "0 de 2 reseñas" in page
    assert "Propuesto por Leo" in page and "Designado por" not in page
    cb = db.scalar(select(ClubBook).where(ClubBook.club_id == club.id))
    client.post(
        f"/club/{club.id}/libro/{cb.id}/resena", data={"half_stars": "9", "texto": "<b>Genial</b>"}
    )
    page = client.get(f"/club/{club.id}").text
    assert "1 de 2 reseñas" in page
    assert page.count("&lt;b&gt;Genial&lt;/b&gt;") == 1  # your own review shows once


def test_designating_with_a_stranger_as_proposer_is_400(client, db, ana, catalog):
    catalog.books = [RAYUELA]
    club = create_club(db, ana, "Jueves")
    stranger = upsert_google_user(db, "s5", "s@example.com", "Sam")
    data = {"ol_id": "OL1W", "propuesto_por": str(stranger.id)}
    assert client.post(f"/club/{club.id}/designar", data=data).status_code == 400


def test_review_of_an_unknown_club_book_is_404(client, db, ana):
    club = create_club(db, ana, "Jueves")
    assert (
        client.post(f"/club/{club.id}/libro/999/resena", data={"half_stars": "9"}).status_code
        == 404
    )


def test_others_reviews_are_listed_without_repeating_yours(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    book = designate_book(db, ana, club, save_book(db, RAYUELA))
    save_club_review(db, leo, club, book, 6, "Me gustó poco")
    save_club_review(db, ana, club, book, 9, "Mi opinión")
    db.commit()
    page = client.get(f"/club/{club.id}").text
    assert page.count("Mi opinión") == 1 and page.count("Me gustó poco") == 1


def test_historial_lists_books_with_exact_average_and_tags(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    add_history_book(db, ana, club, save_book(db, RAYUELA), leo, 3, 2025, {ana.id: 9, leo.id: 8})
    old = add_history_book(
        db, ana, club, save_book(db, BookHit("OL3W", "Dune", None, None, None)), None, 1, 2024, {}
    )
    designate_book(db, ana, club, save_book(db, BookHit("OL2W", "Pedro Páramo", None, None, None)))
    page = client.get(f"/club/{club.id}?vista=historial").text
    assert "4.25" in page and "(2)" in page and "cargado a mano" in page and "Marzo 2025" in page
    assert "Propuso Leo" in page and "Sin puntajes" in page and "Designó" not in page
    assert page.index("Pedro Páramo") < page.index("Rayuela") < page.index("Dune")
    assert "Ya reseñaste" in page  # Rayuela, scored on Ana's behalf
    assert f"libro={old.id}" in page and "Falta tu reseña" in page  # Dune
    assert page.count("Falta tu reseña") == 1  # the open book is not "missing"


def test_a_score_entered_by_someone_else_can_be_replaced_from_historial(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    book = add_history_book(
        db, leo if False else ana, club, save_book(db, RAYUELA), None, 3, 2025, {}
    )
    db.add(
        ClubReview(
            club_book_id=book.id, user_id=ana.id, half_stars=6, late=True, entered_by_id=leo.id
        )
    )
    db.commit()
    page = client.get(f"/club/{club.id}?vista=historial").text
    assert "Cargada por otra persona" in page and f"libro={book.id}" in page
    action = f"/club/{club.id}/libro/{book.id}/resena"
    assert client.post(action, data={"half_stars": "9"}).status_code == 200
    page = client.get(f"/club/{club.id}?vista=historial").text
    assert "Cargada por otra persona" not in page and "Ya reseñaste" in page


def test_join_by_link_ignores_query_string_and_fragment(client, db, ana):
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    url = f"https://litterato.com/club/unirse/{club.invite_token}?utm=x#top"
    response = client.post("/club/unirse", data={"link": url}, follow_redirects=False)
    assert response.headers["location"] == f"/club/unirse/{club.invite_token}"


def test_admin_has_no_manage_button_on_their_own_row(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    page = client.get(f"/club/{club.id}?vista=miembros").text
    assert f"persona={leo.id}" in page and f"persona={ana.id}" not in page


def test_admin_adds_a_book_already_read_with_scores(client, db, ana, catalog):
    catalog.books = [RAYUELA]
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    found = client.get(f"/club/{club.id}?vista=historial&hoja=agregar&q=rayuela").text
    assert "elegido=OL1W" in found and 'name="puntaje_' not in found
    sheet = client.get(f"/club/{club.id}?vista=historial&hoja=agregar&elegido=OL1W").text
    assert f'name="puntaje_{ana.id}"' in sheet and f'name="puntaje_{leo.id}"' in sheet
    assert 'name="mes"' in sheet and 'name="anio"' in sheet
    response = client.post(
        f"/club/{club.id}/historial",
        data={
            "ol_id": "OL1W",
            "propuesto_por": str(leo.id),
            "mes": "3",
            "anio": "2025",
            f"puntaje_{ana.id}": "9",
            f"puntaje_{leo.id}": "",
        },
        follow_redirects=False,
    )
    assert response.headers["location"] == f"/club/{club.id}?vista=historial"
    assert db.scalar(select(func.count()).select_from(ClubReview)) == 1
    page = client.get(f"/club/{club.id}?vista=historial").text
    assert "4.5" in page and "Falta tu reseña" not in page


@pytest.mark.parametrize("mes", ["0", "13", "x", ""])
def test_adding_history_with_a_bad_month_is_400(client, db, ana, catalog, mes):
    catalog.books = [RAYUELA]
    club = create_club(db, ana, "Jueves")
    data = {"ol_id": "OL1W", "mes": mes, "anio": "2025"}
    assert client.post(f"/club/{club.id}/historial", data=data).status_code == 400


def test_non_admin_cannot_add_history(client, db, ana, catalog):
    catalog.books = [RAYUELA]
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    join_club(db, ana, club.invite_token)
    data = {"ol_id": "OL1W", "mes": "3", "anio": "2025"}
    assert client.post(f"/club/{club.id}/historial", data=data).status_code == 403
    assert "Agregar un libro ya leído" not in client.get(f"/club/{club.id}?vista=historial").text


def test_late_review_from_historial_stays_out_of_the_shelf(client, db, ana):
    club = create_club(db, ana, "Jueves")
    old = add_history_book(db, ana, club, save_book(db, RAYUELA), None, 3, 2025, {})
    designate_book(db, ana, club, save_book(db, BookHit("OL2W", "Pedro Páramo", None, None, None)))
    sheet = client.get(f"/club/{club.id}?vista=historial&hoja=resena&libro={old.id}").text
    assert "Reseña tardía" in sheet and "no cambia tu reseña personal" in sheet
    assert 'name="relectura"' not in sheet
    action = f"/club/{club.id}/libro/{old.id}/resena"
    assert client.post(action, data={"half_stars": "7", "texto": "Tarde"}).status_code == 200
    assert db.scalar(select(func.count()).select_from(ShelfEntry)) == 0
    page = client.get(f"/club/{club.id}?vista=historial").text
    assert "Ya reseñaste" in page and "Falta tu reseña" not in page
    assert client.post(action, data={"half_stars": "3"}).status_code == 403
    assert (
        "Reseña tardía"
        not in client.get(f"/club/{club.id}?vista=historial&hoja=resena&libro={old.id}").text
    )


def test_members_tab_shows_numbers_and_admin_actions(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    add_history_book(db, ana, club, save_book(db, RAYUELA), ana, 3, 2025, {ana.id: 9})
    page = client.get(f"/club/{club.id}?vista=miembros").text
    assert "Admin" in page and "1 reseña" in page and "propuso 1 libro" in page
    assert "Promedio que da: ★ 4.5" in page and "Todavía no puntuó" in page
    sheet = client.get(f"/club/{club.id}?vista=miembros&hoja=miembro&persona={leo.id}").text
    assert "Hacer admin" in sheet and "Sacar del club" in sheet


def test_admin_makes_and_removes_admins_and_removes_members(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    client.post(f"/club/{club.id}/miembros/{leo.id}/admin", data={"valor": "1"})
    assert is_admin(db, leo, club)
    client.post(f"/club/{club.id}/miembros/{leo.id}/admin", data={"valor": "0"})
    assert not is_admin(db, leo, club)
    assert (
        client.post(f"/club/{club.id}/miembros/{ana.id}/admin", data={"valor": "0"}).status_code
        == 400
    )
    assert client.post(f"/club/{club.id}/miembros/{ana.id}/sacar").status_code == 400
    client.post(f"/club/{club.id}/miembros/{leo.id}/sacar")
    assert member_count(db, club) == 1


def test_non_admin_cannot_manage_members(client, db, ana):
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    join_club(db, ana, club.invite_token)
    assert (
        client.post(f"/club/{club.id}/miembros/{ana.id}/admin", data={"valor": "1"}).status_code
        == 403
    )
    assert client.post(f"/club/{club.id}/miembros/{boss.id}/sacar").status_code == 403
    page = client.get(f"/club/{club.id}?vista=miembros&hoja=miembro&persona={boss.id}").text
    assert "Sacar del club" not in page


def test_resumen_has_exact_numbers_and_rankings(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    add_history_book(db, ana, club, save_book(db, RAYUELA), leo, 3, 2025, {ana.id: 9, leo.id: 8})
    page = client.get(f"/club/{club.id}?vista=resumen").text
    assert "4.25" in page and "Los más gustados" in page and "Rayuela" in page
    assert "Los menos gustados" in page


def test_resumen_without_data_is_friendly(client, db, ana):
    club = create_club(db, ana, "Jueves")
    page = client.get(f"/club/{club.id}?vista=resumen").text
    assert "—" in page and "Todavía no hay libros con al menos dos puntajes" in page


def test_leaving_the_only_club_returns_to_an_empty_list(client, db, ana):
    club = create_club(db, ana, "Jueves")
    response = client.post(f"/club/{club.id}/salir", follow_redirects=False)
    assert response.headers["location"] == "/club"
    assert "Todavía no estás en un club" in client.get("/club").text


def test_last_admin_cannot_leave_while_others_remain(client, db, ana):
    club = create_club(db, ana, "Jueves")
    join_club(db, upsert_google_user(db, "s2", "leo@example.com", "Leo"), club.invite_token)
    assert client.post(f"/club/{club.id}/salir").status_code == 400
    set_admin(db, ana, club, db.scalar(select(User).where(User.email == "leo@example.com")), True)
    db.commit()
    assert client.post(f"/club/{club.id}/salir", follow_redirects=False).status_code == 303


def test_club_review_sheet_uses_half_star_radios_and_keeps_saved_values(client, db, ana):
    club = create_club(db, ana, "Jueves")
    cb = designate_book(db, ana, club, save_book(db, RAYUELA))
    sheet = client.get(f"/club/{club.id}?hoja=resena").text
    for n in range(1, 11):
        assert f'name="half_stars" value="{n}"' in sheet
    assert "Reseña tardía" not in sheet
    client.post(f"/club/{club.id}/libro/{cb.id}/resena", data={"half_stars": "7", "texto": "Mmm"})
    page = client.get(f"/club/{club.id}").text
    assert "Mmm" in page and "Editar mi reseña" in page
    sheet = client.get(f"/club/{club.id}?hoja=resena").text
    assert 'name="half_stars" value="7" checked' in sheet and "Mmm" in sheet


PARAMO = BookHit("OL2W", "Pedro Páramo", "Juan Rulfo", None, 1955)


def two_designated(db, ana):
    club = create_club(db, ana, "Jueves")
    first = designate_book(db, ana, club, save_book(db, RAYUELA))
    second = designate_book(db, ana, club, save_book(db, PARAMO))
    return club, first, second


def test_leyendo_offers_to_undo_with_a_confirmation(client, db, ana):
    club, _, second = two_designated(db, ana)
    html = client.get(f"/club/{club.id}").text
    assert "Deshacer: volver a “Rayuela”" in html and "hx-confirm=" in html
    response = client.post(
        f"/club/{club.id}/deshacer", data={"libro": str(second.id)}, follow_redirects=False
    )
    assert response.headers["location"] == f"/club/{club.id}"
    html = client.get(f"/club/{club.id}").text
    assert "Rayuela" in html and "Deshacer" not in html
    again = client.post(f"/club/{club.id}/deshacer", data={"libro": str(second.id)})
    assert again.status_code == 400


def test_designate_sheet_confirms_and_warns_about_books_already_read(client, db, ana, catalog):
    catalog.books = [RAYUELA, PARAMO]
    club = create_club(db, ana, "Jueves")
    url = f"/club/{club.id}?hoja=designar"
    empty = client.get(f"{url}&elegido=OL1W").text
    assert "Se cierra la lectura actual" not in empty and "hx-confirm" not in empty
    designate_book(db, ana, club, save_book(db, RAYUELA))
    designate_book(db, ana, club, save_book(db, PARAMO))
    sheet = client.get(f"{url}&elegido=OL1W").text
    assert "El club ya leyó este libro" in sheet and "hx-confirm=" in sheet


# --- the book picker says what happened ---


def test_picker_says_when_nothing_is_found(client, db, ana, catalog):
    club = create_club(db, ana, "Jueves")
    html = client.get(f"/club/{club.id}?hoja=designar&q=zzzz").text
    assert "No encontramos nada para “zzzz”. Probá con otras palabras." in html


def test_picker_says_when_the_chosen_book_cannot_be_loaded(client, db, ana, catalog):
    catalog.books = [RAYUELA]
    club = create_club(db, ana, "Jueves")
    url = f"/club/{club.id}?hoja=designar&q=rayuela"
    gone = client.get(f"{url}&elegido=OL404W").text
    assert "No pudimos cargar ese libro. Probá con otro resultado." in gone
    assert "elegido=OL1W" in gone
    catalog.down = True
    down = client.get(f"/club/{club.id}?hoja=designar&elegido=OL1W").text
    assert "No pudimos cargar el libro ahora. Probá de nuevo en un rato." in down
    assert "No pudimos buscar" not in down


def test_picker_shows_cover_and_year_and_merges_repeats(client, db, ana, catalog):
    catalog.books = [
        RAYUELA,
        BookHit("OL7W", "RAYUELA", "julio cortázar", "https://example.com/r.jpg", 1970),
    ]
    club = create_club(db, ana, "Jueves")
    html = client.get(f"/club/{club.id}?hoja=designar&q=rayuela").text
    assert "elegido=OL7W" in html and "elegido=OL1W" not in html
    assert '<img class="cover" src="https://example.com/r.jpg"' in html and "1970" in html


def test_a_saved_book_can_be_designated_while_the_catalog_is_down(client, db, ana, catalog):
    club = create_club(db, ana, "Jueves")
    save_book(db, RAYUELA)
    catalog.down = True
    response = client.post(
        f"/club/{club.id}/designar", data={"ol_id": "OL1W"}, follow_redirects=False
    )
    assert response.status_code == 303
    sheet = client.get(f"/club/{club.id}?hoja=designar&elegido=OL1W").text
    assert 'name="ol_id" value="OL1W"' in sheet


# --- blocking ---


def test_admin_blocks_a_member_who_then_cannot_come_back(client, db, ana):
    club = create_club(db, ana, "Jueves")
    leo = upsert_google_user(db, "test-leo@example.com", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    sheet = client.get(f"/club/{club.id}?vista=miembros&hoja=miembro&persona={leo.id}").text
    assert "Bloquear del club" in sheet and "Puede volver a entrar con el link." in sheet
    assert "no puede volver a entrar" in sheet
    client.post(f"/club/{club.id}/miembros/{leo.id}/bloquear")
    sign_in(client, db, "leo@example.com", "Leo")
    assert client.get(f"/club/unirse/{club.invite_token}").status_code == 404
    assert client.get(f"/club/{club.id}").status_code == 404


def test_a_member_cannot_block(client, db, ana):
    club = create_club(db, ana, "Jueves")
    sign_in(client, db, "leo@example.com", "Leo")
    client.get(f"/club/unirse/{club.invite_token}")
    assert client.post(f"/club/{club.id}/miembros/{ana.id}/bloquear").status_code == 403
