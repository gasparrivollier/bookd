from bookd.auth import upsert_google_user


def login(client, email="ana@example.com", name="Ana Pérez"):
    return client.get("/test/login", params={"email": email, "name": name}, follow_redirects=False)


def test_signed_out_redirects_to_ingresar(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/ingresar"


def test_login_page_offers_google(client):
    response = client.get("/ingresar")
    assert response.status_code == 200
    assert "Continuar con Google" in response.text


def test_test_login_signs_in(client):
    assert login(client).status_code == 303
    assert client.get("/", follow_redirects=False).status_code == 200


def test_upsert_creates_user_once(db):
    first = upsert_google_user(db, "sub1", "ana@example.com", "Ana Pérez")
    again = upsert_google_user(db, "sub1", "ana@example.com", "Ana Pérez")
    assert first.id == again.id


def test_handle_is_the_first_name_only(db):
    assert upsert_google_user(db, "s1", "a@example.com", "Ana Pérez").handle == "ana"


def test_handle_collision_gets_suffix(db):
    one = upsert_google_user(db, "s1", "a@example.com", "Ana Pérez")
    two = upsert_google_user(db, "s2", "b@example.com", "Ana Perez")
    assert one.handle == "ana" and two.handle.startswith("ana") and two.handle != "ana"


def test_missing_name_uses_email_prefix(db):
    user = upsert_google_user(db, "s1", "pedro.gomez@example.com", "")
    assert user.display_name == "pedro.gomez"
    assert user.handle == "pedrogomez"


def test_logout_clears_session(client):
    login(client)
    assert client.post("/salir", follow_redirects=False).status_code == 303
    assert client.get("/", follow_redirects=False).status_code == 303


def test_google_start_without_credentials_is_503(client):
    assert client.get("/auth/google", follow_redirects=False).status_code == 503


def test_test_login_not_available_outside_test(monkeypatch):
    from bookd.config import get_settings
    from bookd.main import create_app

    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    try:
        from fastapi.testclient import TestClient

        response = TestClient(create_app()).get("/test/login?email=a@b.c", follow_redirects=False)
        assert response.status_code == 404
    finally:
        get_settings.cache_clear()


def test_privacy_policy_is_public_and_says_what_we_keep(client):
    response = client.get("/privacidad", follow_redirects=False)
    assert response.status_code == 200
    for needle in ("Litterato", "correo", "yvoty.support@gmail.com", "No vendemos"):
        assert needle in response.text


def test_login_page_links_to_the_policy(client):
    assert 'href="/privacidad"' in client.get("/ingresar").text
