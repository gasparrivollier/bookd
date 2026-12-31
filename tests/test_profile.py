import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.shelf import set_review, set_state
from bookd.social import follow, is_following


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    from sqlalchemy import select

    from bookd.models import User

    return db.scalar(select(User).where(User.email == "ana@example.com"))


def test_own_profile_shows_cover_grid_for_selected_tab(client, db, ana):
    reading = save_book(db, BookHit("OL1W", "Rayuela", None, "http://c/1.jpg", None))
    wanted = save_book(db, BookHit("OL2W", "Pedro Páramo", None, None, None))
    set_state(db, ana, reading, "reading")
    set_state(db, ana, wanted, "want")
    default = client.get("/perfil").text
    assert "Rayuela" in default and "Pedro Páramo" not in default
    want = client.get("/perfil", params={"estado": "want"}).text
    assert "Pedro Páramo" in want and "Rayuela" not in want


def test_profile_has_logout_and_counts(client, db, ana):
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    follow(db, ana, leo)
    html = client.get("/perfil").text
    assert "Cerrar sesión" in html
    assert "<b>1</b><span>siguiendo</span>" in html


def test_profile_stats_count_read_and_reading(client, db, ana):
    for i, state in enumerate(["read", "read", "reading", "want"]):
        book = save_book(db, BookHit(f"OL{i}W", f"Libro {i}", None, None, None))
        set_state(db, ana, book, state)
    html = client.get("/perfil").text
    assert "<b>2</b><span>leídos</span>" in html
    assert "<b>1</b><span>leyendo</span>" in html


def test_own_profile_has_theme_switch_and_others_do_not(client, db, ana):
    own = client.get("/perfil").text
    for choice in ("light", "dark", "auto"):
        assert f'data-theme-choice="{choice}"' in own
    leo = upsert_google_user(db, "s3", "leo3@example.com", "Leo")
    other = client.get(f"/u/{leo.handle}").text
    assert "data-theme-choice" not in other


def test_unknown_tab_falls_back_to_reading(client, ana):
    assert client.get("/perfil", params={"estado": "zzz"}).status_code == 200


def test_unknown_handle_is_404(client, ana):
    assert client.get("/u/nadie").status_code == 404


def test_other_profile_has_follow_button_and_own_does_not(client, db, ana):
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    assert "Seguir" in client.get(f"/u/{leo.handle}").text
    assert "Seguir" not in client.get(f"/u/{ana.handle}").text


def test_follow_and_unfollow_routes(client, db, ana):
    leo = upsert_google_user(db, "s2", "leo@example.com", "Leo")
    response = client.post(f"/u/{leo.handle}/seguir", headers={"HX-Request": "true"})
    assert response.status_code == 200 and "Dejar de seguir" in response.text
    assert is_following(db, ana, leo)
    client.post(f"/u/{leo.handle}/dejar-de-seguir", follow_redirects=False)
    assert not is_following(db, ana, leo)


def test_follow_self_is_400(client, ana):
    assert client.post(f"/u/{ana.handle}/seguir").status_code == 400


def test_search_page_finds_people(client, db, ana):
    upsert_google_user(db, "s2", "j@example.com", "José Álvarez")
    html = client.get("/buscar", params={"q": "jose"}).text
    assert ">José</a>" in html and "Álvarez" not in html and 'href="/u/jose"' in html


def test_profile_requires_sign_in(client):
    assert client.get("/perfil", follow_redirects=False).status_code == 303


def _rated_shelf(db, ana):
    rated = save_book(db, BookHit("OL10W", "Con nota", None, None, None))
    unrated = save_book(db, BookHit("OL11W", "Sin nota", None, None, None))
    reading = save_book(db, BookHit("OL12W", "En curso", None, None, None))
    set_state(db, ana, rated, "read")
    set_review(db, ana, rated, 9, None)
    set_state(db, ana, unrated, "read")
    set_state(db, ana, reading, "reading")


def test_read_tab_shows_rating_bar_under_rated_covers_only(client, db, ana):
    _rated_shelf(db, ana)
    html = client.get("/perfil", params={"estado": "read"}).text
    assert html.count('class="rate"') == 1 and "★★★★½" in html


def test_other_tabs_have_no_rating_bar(client, db, ana):
    _rated_shelf(db, ana)
    assert 'class="rate"' not in client.get("/perfil", params={"estado": "reading"}).text
    assert 'class="rate"' not in client.get("/perfil", params={"estado": "want"}).text


def test_following_updates_the_followers_counter_without_reloading(client, db, ana):
    leo = upsert_google_user(db, "s-count", "count@example.com", "Leo")
    response = client.post(f"/u/{leo.handle}/seguir", headers={"HX-Request": "true"})
    assert 'id="followers-count"' in response.text and 'hx-swap-oob="true"' in response.text
    assert "<b>1</b>" in response.text
    assert "hx-swap-oob" not in client.get(f"/u/{leo.handle}").text
