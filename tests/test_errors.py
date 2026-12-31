import pytest
from fastapi.testclient import TestClient


def sign_in(client):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})


def test_unknown_person_shows_friendly_html_not_json(client):
    sign_in(client)
    response = client.get("/u/nadie")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert "Persona no encontrada" in response.text and "detail" not in response.text
    assert 'class="tabbar"' in response.text


def test_unknown_route_has_spanish_message(client):
    sign_in(client)
    response = client.get("/no-existe")
    assert response.status_code == 404 and "No encontramos esa página." in response.text


def test_signed_out_error_has_no_bottom_bar_and_redirects_still_work(client):
    assert 'class="tabbar"' not in client.get("/no-existe").text
    redirect = client.get("/", follow_redirects=False)
    assert redirect.status_code == 303 and redirect.headers["location"] == "/ingresar"


def test_forbidden_club_action_is_html(client, db):
    from bookd.auth import upsert_google_user
    from bookd.clubs import create_club, join_club

    sign_in(client)
    from sqlalchemy import select

    from bookd.models import User

    ana = db.scalar(select(User).where(User.email == "ana@example.com"))
    boss = upsert_google_user(db, "s9", "boss@example.com", "Boss")
    club = create_club(db, boss, "Jueves")
    join_club(db, ana, club.invite_token)
    response = client.post(f"/club/{club.id}/designar", data={"ol_id": "OL1W"})
    assert response.status_code == 403 and "Solo un admin puede hacer esto" in response.text


@pytest.mark.parametrize("query", ["?error=access_denied", ""])
def test_a_failed_google_sign_in_goes_back_to_the_login_page(client, query):
    response = client.get(f"/auth/callback{query}", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/ingresar?error=1"
    assert "No pudimos ingresar con Google" in client.get("/ingresar?error=1").text
    assert "No pudimos ingresar con Google" not in client.get("/ingresar").text


def test_an_unexpected_error_shows_a_friendly_page(app):
    def boom():
        raise RuntimeError("secret detail")

    app.add_api_route("/boom", boom)
    response = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert response.status_code == 500
    assert "Algo salió mal" in response.text and "secret detail" not in response.text


def test_a_failed_shelf_button_answers_with_a_fragment(client, catalog):
    sign_in(client)
    catalog.down = True
    response = client.post(
        "/libro/OL3W/estado",
        data={"estado": "want"},
        headers={"HX-Request": "true", "HX-Target": "shelf"},
    )
    assert response.status_code == 503
    assert 'role="alert"' in response.text
    assert "<main" not in response.text and "tabbar" not in response.text
    assert response.headers["HX-Reswap"] == "beforeend"


def test_a_sheet_form_error_stays_inside_the_sheet(client, db):
    from sqlalchemy import select

    from bookd.catalog import BookHit, save_book
    from bookd.clubs import add_history_book, create_club
    from bookd.models import User

    sign_in(client)
    ana = db.scalar(select(User).where(User.email == "ana@example.com"))
    club = create_club(db, ana, "Jueves")
    book = save_book(db, BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963))
    old = add_history_book(db, ana, club, book, None, 3, 2020, {})
    response = client.post(
        f"/club/{club.id}/libro/{old.id}/resena",
        headers={"HX-Request": "true", "X-Form-Errors": "inline"},
    )
    assert response.status_code == 400
    assert "Poné un puntaje o escribí algo." in response.text and "<main" not in response.text
    assert response.headers["HX-Retarget"] == "#sheet-form"
    assert response.headers["HX-Reselect"] == ".inline-error"


def test_an_error_under_a_filtered_target_is_not_filtered_out(client):
    sign_in(client)
    response = client.get("/u/nadie", headers={"HX-Request": "true", "HX-Target": "shelf-results"})
    assert response.headers["HX-Reselect"] == ".inline-error"
