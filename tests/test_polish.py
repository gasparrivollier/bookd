"""Accessibility and visual consistency details that can be checked in the HTML."""

import pytest
from sqlalchemy import select

from bookd.catalog import save_book
from bookd.clubs import add_history_book, create_club, designate_book
from bookd.models import ImportJob, User
from bookd.shelf import set_state
from bookd.templating import format_average
from tests.test_club_pages import RAYUELA


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


@pytest.mark.parametrize("value, shown", [(4.0, "4"), (4.5, "4,5"), (4.25, "4,25"), (10.0, "10")])
def test_averages_use_a_comma_and_no_spare_zeros(value, shown):
    assert format_average(value) == shown


@pytest.mark.parametrize("path", ["/importar", "/importar/pendientes", "/privacidad"])
def test_one_back_control_per_page(client, ana, path):
    assert client.get(path).text.count('class="back"') == 1


def test_fields_and_tabs_are_named(client, db, ana):
    assert 'aria-label="Buscar libros o personas"' in client.get("/buscar").text
    assert 'aria-current="page">' in client.get("/perfil?estado=read").text.split("<nav")[1]
    assert 'type="text"' in client.get("/perfil/usuario").text
    club = create_club(db, ana, "Jueves")
    add_history_book(db, ana, club, save_book(db, RAYUELA), None, 3, 2020, {})
    history = client.get(f"/club/{club.id}?vista=historial").text
    assert 'alt="Rayuela"' in history or 'aria-label="Rayuela"' in history
    assert "mar 2020" in history
    sheet = client.get(f"/club/{club.id}?vista=historial&hoja=agregar&elegido=OL1W").text
    assert 'aria-modal="true"' in sheet and "<legend>Puntajes (opcional)</legend>" in sheet
    assert 'aria-label="Buscá el libro"' in sheet
    designate_book(db, ana, club, save_book(db, RAYUELA))
    review = client.get(f"/club/{club.id}?hoja=resena").text
    assert 'role="dialog"' in review and 'aria-modal="true"' in review


def test_singular_counts(client, db, ana):
    set_state(db, ana, save_book(db, RAYUELA), "read")
    assert "<span>leído</span>" in client.get("/perfil").text
    job = ImportJob(user_id=ana.id, status="done", rows=[], total=1, shelf_read=1)
    db.add(job)
    db.flush()
    assert "<strong>1</strong> leído ·" in client.get(f"/importar/{job.id}").text
