import pytest
from sqlalchemy import select

from bookd.auth import upsert_google_user
from bookd.models import User, UsernameAlias
from bookd.usernames import change_username, normalize, suggest


def signup(db, n, name):
    return upsert_google_user(db, f"s-un{n}", f"un{n}@example.com", name)


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana Pérez"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def test_new_users_get_a_handle_from_the_first_name_only(db):
    user = signup(db, 1, "Gaspar Rivollier")
    assert user.handle == "gaspar" and "rivollier" not in user.handle


def test_clashing_first_names_get_a_numeric_suffix_never_a_surname(db):
    first, second = signup(db, 2, "Julia Soto"), signup(db, 3, "Julia Vega")
    assert first.handle == "julia"
    assert second.handle != "julia" and second.handle.startswith("julia")
    assert "vega" not in second.handle


@pytest.mark.parametrize("name", ["Ñandú López", "  ", "李 雷", "X"])
def test_odd_names_still_yield_a_valid_handle(db, name):
    handle = suggest(db, name)
    assert normalize(handle) == handle and 3 <= len(handle) <= 20


@pytest.mark.parametrize(
    "raw,expected",
    [("@Gaspar", "gaspar"), ("  Ana_9 ", "ana_9"), ("ab", None), ("a" * 21, None),
     ("con espacio", None), ("ñandu", None), ("a-b", None), ("@@x", None)],
)  # fmt: skip
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_change_username_updates_search_name_and_keeps_the_old_one_as_alias(db):
    user = signup(db, 4, "Leo Gómez")
    assert change_username(db, user, "@Leo_Lee") is None
    assert user.handle == "leo_lee" and "leo_lee" in user.search_name
    assert db.scalar(select(UsernameAlias.user_id).where(UsernameAlias.handle == "leo")) == user.id


def test_change_username_rejects_taken_invalid_and_other_peoples_old_handles(db):
    first, second = signup(db, 5, "Mara Díaz"), signup(db, 6, "Nico Paz")
    assert "ocupado" in change_username(db, second, first.handle)
    assert "3 a 20" in change_username(db, second, "ab")
    change_username(db, first, "mara_d")  # frees "mara" but only as a redirect for first
    assert "ocupado" in change_username(db, second, "mara")


def test_can_take_back_your_own_old_handle(db):
    user = signup(db, 7, "Rita Gil")
    change_username(db, user, "rita_g")
    assert change_username(db, user, "rita") is None and user.handle == "rita"
    assert db.query(UsernameAlias).filter_by(handle="rita").count() == 0


def test_same_handle_is_a_noop(db):
    user = signup(db, 8, "Omar Ruiz")
    assert change_username(db, user, user.handle) is None


def test_old_profile_address_redirects_to_the_new_one(client, db, ana):
    other = signup(db, 9, "Sol Mena")
    old = other.handle
    change_username(db, other, "sol_m")
    response = client.get(f"/u/{old}", follow_redirects=False)
    assert response.status_code == 301 and response.headers["location"] == "/u/sol_m"
    assert client.get("/u/sol_m").status_code == 200


def test_following_through_an_old_address_still_works(client, db, ana):
    other = signup(db, 10, "Tito Mena")
    old = other.handle
    change_username(db, other, "tito_m")
    assert client.post(f"/u/{old}/seguir", follow_redirects=False).status_code == 303


def test_search_shows_at_username_and_ranks_exact_match_first(client, db, ana):
    signup(db, 11, "Gaspar Uno")
    second = signup(db, 12, "Gaspar Dos")
    change_username(db, second, "gaspar_dos")
    html = client.get("/buscar", params={"q": "@gaspar_dos"}).text
    assert "@gaspar_dos" in html
    html = client.get("/buscar", params={"q": "gaspar"}).text
    assert html.index("@gaspar<") < html.index("@gaspar_dos")


def test_search_without_at_finds_by_username(client, db, ana):
    user = signup(db, 13, "Quién Sea")
    change_username(db, user, "el_lector")
    assert "@el_lector" in client.get("/buscar", params={"q": "el_lector"}).text


def test_profile_shows_username_and_owner_gets_edit_link(client, db, ana):
    other = signup(db, 14, "Vera Cruz")
    assert f"@{other.handle}" in client.get(f"/u/{other.handle}").text
    assert 'href="/perfil/usuario"' not in client.get(f"/u/{other.handle}").text
    assert 'href="/perfil/usuario"' in client.get("/perfil").text


def test_edit_form_and_submit(client, db, ana):
    assert f'value="{ana.handle}"' in client.get("/perfil/usuario").text
    response = client.post("/perfil/usuario", data={"usuario": "@Ana_P"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/perfil"
    db.refresh(ana)
    assert ana.handle == "ana_p"


def test_edit_form_shows_errors_and_keeps_the_input(client, db, ana):
    signup(db, 15, "Zoe Ibarra")
    response = client.post("/perfil/usuario", data={"usuario": "zoe"})
    assert (
        response.status_code == 400
        and "ocupado" in response.text
        and 'value="zoe"' in response.text
    )
    response = client.post("/perfil/usuario", data={"usuario": "x"})
    assert response.status_code == 400 and "3 a 20" in response.text


def test_signed_out_cannot_edit(client):
    assert client.get("/perfil/usuario", follow_redirects=False).headers["location"] == "/ingresar"
    assert (
        client.post("/perfil/usuario", data={"usuario": "abc"}, follow_redirects=False).status_code
        == 303
    )
