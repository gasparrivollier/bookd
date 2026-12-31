from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from bookd.catalog import BookHit, save_book
from bookd.clubs import create_club, current_book, designate_book
from bookd.models import Book, ClubReview, ShelfEntry, User
from bookd.shelf import set_review, set_state

HIT = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


@pytest.fixture
def club(db, ana):
    club = create_club(db, ana, "Jueves")
    designate_book(db, ana, club, save_book(db, HIT))
    db.commit()
    return club


def entry_of(db, user):
    db.expire_all()
    return db.scalar(select(ShelfEntry).where(ShelfEntry.user_id == user.id))


# --- date: day / month / year selects in Spanish instead of the browser's own (US) format


def test_sheet_asks_the_date_with_spanish_day_month_year_selects(client, catalog, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    html = client.get("/libro/OL1W?resenar=1").text
    assert 'type="date"' not in html
    for name in ("dia", "mes", "anio"):
        assert f'<select name="{name}"' in html
    assert "Diciembre" in html and "Enero" in html


def test_day_month_year_are_saved_as_the_finish_date(client, catalog, db, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    client.post(
        "/libro/OL1W/resena", data={"half_stars": "8", "dia": "3", "mes": "2", "anio": "2025"}
    )
    assert entry_of(db, ana).read_at.date() == date(2025, 2, 3)


def test_a_day_the_month_does_not_have_is_clamped(client, catalog, db, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    client.post("/libro/OL1W/resena", data={"dia": "31", "mes": "2", "anio": "2025"})
    assert entry_of(db, ana).read_at.date() == date(2025, 2, 28)


def test_the_sheet_preselects_the_saved_date(client, catalog, db, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    client.post("/libro/OL1W/resena", data={"dia": "3", "mes": "2", "anio": "2025"})
    html = client.get("/libro/OL1W?resenar=1").text
    assert '<option value="3" selected>' in html
    assert '<option value="2" selected>' in html
    assert '<option value="2025" selected>' in html


def test_a_future_date_is_still_refused(client, catalog, ana):
    catalog.books = [HIT]
    client.post("/libro/OL1W/estado", data={"estado": "read"})
    response = client.post(
        "/libro/OL1W/resena", data={"dia": "1", "mes": "1", "anio": str(date.today().year + 1)}
    )
    assert response.status_code == 400


# --- history: opening, closing and saving the sheet must not add back-button stops


def test_sheet_links_and_form_swap_in_place_without_pushing_history(client, catalog, db, ana):
    save_book(db, HIT)
    book = db.scalar(select(Book))
    set_state(db, ana, book, "read")
    set_review(db, ana, book, 8, "x")
    db.commit()
    page = client.get("/libro/OL1W").text
    assert 'hx-get="/libro/OL1W?resenar=1"' in page and 'hx-push-url="false"' in page
    sheet = client.get("/libro/OL1W?resenar=1").text
    assert 'hx-post="/libro/OL1W/resena"' in sheet
    assert 'hx-get="/libro/OL1W"' in sheet  # the Cerrar link


# --- club: the same sheet, so the finish date can be set there too


def test_club_page_has_a_button_not_an_inline_form(client, club):
    html = client.get(f"/club/{club.id}").text
    assert 'name="half_stars"' not in html
    assert (
        f'hx-get="/club/{club.id}?vista=leyendo&hoja=resena"' in html
        and "Escribir mi reseña" in html
    )


def test_club_sheet_has_rating_heart_date_and_posts_to_the_club(client, db, club):
    html = client.get(f"/club/{club.id}?hoja=resena").text
    assert f'hx-post="/club/{club.id}/libro/{current_book(db, club).id}/resena"' in html
    for needle in ('name="half_stars"', 'name="favorito"', '<select name="dia"', 'name="texto"'):
        assert needle in html


def test_club_review_with_date_and_heart_marks_it_read_for_the_club(client, db, ana, club):
    response = client.post(
        f"/club/{club.id}/libro/{current_book(db, club).id}/resena",
        data={
            "half_stars": "9",
            "texto": "Genial",
            "favorito": "1",
            "dia": "5",
            "mes": "1",
            "anio": "2025",
        },
        follow_redirects=False,
    )
    assert (
        response.status_code == 303
        and response.headers["location"] == f"/club/{club.id}?vista=leyendo"
    )
    entry = entry_of(db, ana)
    assert entry.state == "read" and entry.favorite
    assert entry.half_stars == 9 and entry.read_at.date() == date(2025, 1, 5)
    copy = db.scalar(select(ClubReview).where(ClubReview.user_id == ana.id))
    assert copy.club_book.club_id == club.id and copy.favorite and copy.half_stars == 9
    assert copy.read_at == entry.read_at


def test_opening_the_club_sheet_does_not_mark_the_book_read(client, db, ana, club):
    client.get(f"/club/{club.id}?hoja=resena")
    assert entry_of(db, ana) is None


def test_club_review_without_date_keeps_working(client, db, ana, club):
    client.post(
        f"/club/{club.id}/libro/{current_book(db, club).id}/resena",
        data={"half_stars": "6", "texto": "ok"},
    )
    entry = entry_of(db, ana)
    assert entry.half_stars == 6 and entry.read_at.date() == datetime.now(UTC).date()
