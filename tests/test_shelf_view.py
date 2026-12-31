from datetime import UTC, datetime

import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import ShelfEntry
from bookd.shelf import set_review, set_state
from bookd.shelf_view import build_view


@pytest.fixture
def ana(client, db):
    from sqlalchemy import select

    from bookd.models import User

    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def stamp(day):
    return datetime(*day, 12, tzinfo=UTC)  # noon, as the app stores bare dates


def add(db, user, n, title, author, state, stars=None, read=None, added=None):
    book = save_book(db, BookHit(f"OL{n}W", title, author, None, None))
    entry = set_state(db, user, book, state)
    if stars:
        set_review(db, user, book, stars, None)
    if read:
        entry.read_at = stamp(read)
    if added:
        entry.added_at = stamp(added)
    db.flush()
    return entry


@pytest.fixture
def library(db, ana):
    add(db, ana, 1, "Rayuela", "Julio Cortázar", "read", 10, (2024, 3, 1), (2023, 1, 1))
    add(db, ana, 2, "Pedro Páramo", "Juan Rulfo", "read", 8, (2025, 6, 1), (2025, 2, 1))
    add(db, ana, 3, "Ficciones", "Jorge Luis Borges", "read", None, (2025, 9, 1), (2024, 5, 1))
    add(db, ana, 4, "El Aleph", "Jorge Luis Borges", "want", None, None, (2025, 1, 1))
    add(db, ana, 5, "Zama", "Antonio Di Benedetto", "want", None, None, (2025, 5, 1))
    return db.query(ShelfEntry).all()


def view_of(entries, estado, params, general=None):
    return build_view([e for e in entries if e.state == estado], estado, params, general)


def titles(view):
    return [e.book.title for e in view.entries]


def general_of(library, **by_title):
    ids = {e.book.title: e.book_id for e in library}
    return {ids[title.replace("_", " ")]: value for title, value in by_title.items()}


READ = ["Rayuela", "Pedro Páramo", "Ficciones"]


@pytest.mark.parametrize(
    ("estado", "orden", "expected"),
    [
        ("read", "", ["Ficciones", "Pedro Páramo", "Rayuela"]),  # default: read date, newest
        ("read", "leida_asc", ["Rayuela", "Pedro Páramo", "Ficciones"]),
        ("read", "agregada", ["Pedro Páramo", "Ficciones", "Rayuela"]),
        ("read", "agregada_asc", ["Rayuela", "Ficciones", "Pedro Páramo"]),
        ("read", "mi_puntaje", ["Rayuela", "Pedro Páramo", "Ficciones"]),  # unrated last
        ("read", "titulo", ["Ficciones", "Pedro Páramo", "Rayuela"]),
        ("read", "autor", ["Ficciones", "Pedro Páramo", "Rayuela"]),  # Jorge < Juan < Julio
        ("want", "", ["Zama", "El Aleph"]),  # default: added, newest
        ("want", "agregada_asc", ["El Aleph", "Zama"]),
        ("want", "autor", ["Zama", "El Aleph"]),  # Antonio < Jorge
        ("want", "titulo", ["El Aleph", "Zama"]),
    ],
)
def test_sorts(library, estado, orden, expected):
    params = {"orden": orden} if orden else {}
    result = titles(view_of(library, estado, params))
    assert result == expected


def test_sort_by_general_rating_puts_unrated_last(library):
    general = general_of(library, Pedro_Páramo=9.0, Rayuela=6.5)
    assert titles(view_of(library, "read", {"orden": "general"}, general)) == [
        "Pedro Páramo",
        "Rayuela",
        "Ficciones",
    ]


def test_orders_that_do_not_apply_to_the_tab_fall_back_to_its_default(library):
    for orden in ("leida", "mi_puntaje", "xx"):
        assert titles(view_of(library, "want", {"orden": orden})) == ["Zama", "El Aleph"]


@pytest.mark.parametrize(
    ("puntaje", "expected"),
    [("5", ["Rayuela"]), ("4", ["Pedro Páramo", "Rayuela"]), ("sin", ["Ficciones"])],
)
def test_my_rating_filter(library, puntaje, expected):
    assert sorted(titles(view_of(library, "read", {"puntaje": puntaje}))) == sorted(expected)


def test_general_rating_filter(library):
    general = general_of(library, Pedro_Páramo=9.0, Rayuela=6.5)
    assert titles(view_of(library, "read", {"general": "4"}, general)) == ["Pedro Páramo"]
    assert sorted(titles(view_of(library, "read", {"general": "3"}, general))) == [
        "Pedro Páramo",
        "Rayuela",
    ]
    assert titles(view_of(library, "read", {"general": "sin"}, general)) == ["Ficciones"]
    assert titles(view_of(library, "want", {"general": "sin"}, general)) == ["Zama", "El Aleph"]


def test_read_year_filter_and_options(library):
    view = view_of(library, "read", {"anio": "2025"})
    assert sorted(titles(view)) == ["Ficciones", "Pedro Páramo"]
    assert view.years_read == [2025, 2024]
    assert view_of(library, "read", {"anio": "abc"}).filtered is False
    assert view_of(library, "read", {"anio": "1999"}).filtered is False


def test_added_year_filter_on_both_tabs(library):
    assert titles(view_of(library, "read", {"agregado": "2024"})) == ["Ficciones"]
    assert titles(view_of(library, "want", {"agregado": "2025"})) == ["Zama", "El Aleph"]
    assert view_of(library, "read", {}).years_added == [2025, 2024, 2023]


def test_author_filter_and_options_on_both_tabs(library):
    view = view_of(library, "want", {"autor": "Antonio Di Benedetto"})
    assert titles(view) == ["Zama"]
    assert view.authors == ["Antonio Di Benedetto", "Jorge Luis Borges"]
    assert titles(view_of(library, "read", {"autor": "Jorge Luis Borges"})) == ["Ficciones"]


def test_text_search_matches_title_or_author_ignoring_accents(library):
    assert titles(view_of(library, "read", {"q": "cortazar"})) == ["Rayuela"]
    assert titles(view_of(library, "read", {"q": "PARAMO"})) == ["Pedro Páramo"]
    assert titles(view_of(library, "read", {"q": "borges"})) == ["Ficciones"]


def test_filters_that_do_not_apply_to_the_tab_are_ignored(library):
    assert len(view_of(library, "want", {"puntaje": "5", "anio": "1999"}).entries) == 2


def test_total_and_filtered_flag(library):
    view = view_of(library, "read", {"puntaje": "5"})
    assert (view.total, len(view.entries), view.filtered) == (3, 1, True)
    assert view_of(library, "read", {}).filtered is False


def test_reading_tab_has_no_controls(library):
    assert build_view([], "reading", {}).controls is False
    assert view_of(library, "read", {}).controls is True


def test_profile_page_applies_filters_and_shows_count(client, db, ana, library):
    html = client.get("/perfil", params={"estado": "read", "puntaje": "5"}).text
    assert "Rayuela" in html and "Pedro Páramo" not in html
    assert "1 de 3" in html


def test_profile_page_uses_every_readers_ratings_for_general_rating(client, db, ana, library):
    leo = upsert_google_user(db, "s9", "leo@example.com", "Leo")
    rayuela = save_book(db, BookHit("OL1W", "Rayuela", None, None, None))
    set_state(db, leo, rayuela, "read")
    set_review(db, leo, rayuela, 2, None)  # avg of 10 and 2 = 6 -> "3 or more"
    html = client.get("/perfil", params={"estado": "read", "general": "4"}).text
    assert "Pedro Páramo" in html and "Rayuela" not in html  # Pedro avg 8, Rayuela avg 6
    html = client.get("/perfil", params={"estado": "read", "general": "3"}).text
    assert "Rayuela" in html


def test_profile_page_empty_result_offers_to_clear(client, db, ana, library):
    html = client.get("/perfil", params={"estado": "read", "q": "zzzz"}).text
    assert "Ningún libro coincide" in html and 'href="?estado=read"' in html


def test_profile_page_controls_per_tab(client, db, ana, library):
    read = client.get("/perfil", params={"estado": "read"}).text
    want = client.get("/perfil", params={"estado": "want"}).text
    assert 'name="orden"' in read and 'name="puntaje"' in read and 'name="anio"' in read
    assert 'name="orden"' in want and 'name="general"' in want
    assert 'name="puntaje"' not in want and 'name="anio"' not in want
    assert 'name="orden"' not in client.get("/perfil", params={"estado": "reading"}).text


def test_other_profile_sorts_too(client, db, ana, library):
    html = client.get(f"/u/{ana.handle}", params={"estado": "want", "orden": "agregada_asc"}).text
    assert html.index("El Aleph") < html.index("Zama")


def test_new_entries_get_an_added_date(db, ana):
    entry = add(db, ana, 9, "Nuevo", None, "want")
    db.refresh(entry)
    assert entry.added_at is not None


def test_view_counts_active_filters_and_names_the_sort(library):
    view = view_of(library, "read", {"puntaje": "4", "q": "pedro", "orden": "titulo"})
    assert view.active_filters == 2 and view.sort_label == "Título A-Z"
    assert view_of(library, "read", {}).active_filters == 0


def test_shelf_controls_live_in_two_collapsed_menus(client, db, ana, library):
    html = client.get("/perfil", params={"estado": "read", "puntaje": "5"}).text
    assert html.count('<details class="menu"') == 2
    assert '<details class="menu" open' not in html
    assert "Ordenar" in html and "Fecha leída (reciente)" in html
    assert "data-filter-badge>1<" in html  # one active filter
    assert 'type="radio" name="orden"' in html
