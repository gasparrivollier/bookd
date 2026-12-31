"""Removing club books, clearer review sheet, local dates."""

from datetime import datetime

import pytest
from sqlalchemy import select

from bookd import clock
from bookd.auth import upsert_google_user
from bookd.catalog import save_book
from bookd.club_reviews import save_club_review
from bookd.clubs import (
    add_history_book,
    create_club,
    current_book,
    designate_book,
    join_club,
    remove_club_book,
)
from bookd.models import ClubBook, ClubReview, ShelfEntry, User
from tests.test_club_pages import PARAMO, RAYUELA


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


@pytest.fixture
def club(db, ana):
    return create_club(db, ana, "Jueves")


def test_removing_the_open_book_reopens_nothing(client, db, ana, club):
    first = designate_book(db, ana, club, save_book(db, PARAMO))
    current = designate_book(db, ana, club, save_book(db, RAYUELA))
    save_club_review(db, ana, club, current, 8, "buena")
    remove_club_book(db, ana, club, current)
    assert current_book(db, club) is None and first.finished_at is not None
    assert db.query(ClubReview).count() == 0 and db.query(ShelfEntry).count() == 1
    client.post(f"/club/{club.id}/libro/{first.id}/borrar")
    assert db.query(ClubBook).count() == 0
    assert "Todavía no hay libro elegido" in client.get(f"/club/{club.id}").text


def test_only_an_admin_removes_and_only_from_their_club(client, db, ana, club):
    entry = add_history_book(db, ana, club, save_book(db, RAYUELA), None, 3, 2020, {})
    other = create_club(db, ana, "Otro")
    with pytest.raises(ValueError):
        remove_club_book(db, ana, other, entry)
    leo = upsert_google_user(db, "test-leo@example.com", "leo@example.com", "Leo")
    join_club(db, leo, club.invite_token)
    client.get("/test/login", params={"email": "leo@example.com", "name": "Leo"})
    assert client.post(f"/club/{club.id}/libro/{entry.id}/borrar").status_code == 403


def test_history_has_a_remove_button_and_the_sheet_says_it_is_loaded(client, db, ana, club):
    book = save_book(db, RAYUELA)
    add_history_book(db, ana, club, book, None, 3, 2020, {})
    assert "Se borran sus reseñas del club" in client.get(f"/club/{club.id}?vista=historial").text
    sheet = client.get(f"/club/{club.id}?vista=historial&hoja=agregar&elegido=OL1W").text
    assert "Ya está en el historial (marzo 2020)." in sheet
    with pytest.raises(ValueError):
        add_history_book(db, ana, club, book, None, 3, 2020, {})


def test_choosing_another_book_keeps_what_was_filled_in(client, db, ana, club, catalog):
    catalog.books = [RAYUELA]
    base = f"/club/{club.id}?vista=historial&hoja=agregar&mes=3&anio=2020&puntaje_{ana.id}=7"
    results = client.get(base + "&q=rayuela").text
    assert f'name="puntaje_{ana.id}" value="7"' in results and "anio=2020" in results
    sheet = client.get(base + "&elegido=OL1W").text
    assert '<option value="3" selected>' in sheet and '<option value="2020" selected>' in sheet
    assert '<option value="7" selected>' in sheet


def test_the_review_sheet_says_what_saving_does(client, db, ana, club):
    current = designate_book(db, ana, club, save_book(db, RAYUELA))
    sheet = client.get(f"/club/{club.id}?hoja=resena").text
    assert "Al guardar, lo marcás como leído." in sheet and "Marcado como leído" not in sheet
    response = client.post(f"/club/{club.id}/libro/{current.id}/resena")
    assert "Guardado sin puntaje ni reseña: no cuenta para el club." in response.text
    assert "Marcado como leído" in client.get(f"/club/{club.id}?hoja=resena").text


def test_dates_follow_argentina_not_utc(client, db, ana, club, monkeypatch):
    late = datetime(2026, 12, 31, 22, 0, tzinfo=clock.LOCAL)
    monkeypatch.setattr(clock, "local_now", lambda: late)
    designate_book(db, ana, club, save_book(db, RAYUELA))
    sheet = client.get(f"/club/{club.id}?hoja=resena").text
    assert '<option value="31" selected>31</option>' in sheet
    assert '<option value="12" selected>Diciembre</option>' in sheet
    assert '<option value="2026" selected>2026</option>' in sheet


def test_history_refuses_a_future_month(db, ana, club, monkeypatch):
    monkeypatch.setattr(clock, "local_now", lambda: datetime(2026, 3, 10, tzinfo=clock.LOCAL))
    with pytest.raises(ValueError):
        add_history_book(db, ana, club, save_book(db, RAYUELA), None, 4, 2026, {})
