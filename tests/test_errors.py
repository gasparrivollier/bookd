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
