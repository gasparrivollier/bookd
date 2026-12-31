import pytest
from sqlalchemy import select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.models import Book, ImportJob, ShelfEntry, User
from bookd.routes.imports import get_launcher
from bookd.shelf import set_state

HEADER = (
    "Book Id,Title,Author,ISBN,ISBN13,My Rating,Original Publication Year,Date Read,"
    "Date Added,Exclusive Shelf,My Review"
)
CSV = "\n".join(
    [HEADER, '1,Dune,Frank Herbert,,,5,1965,2024/03/15,2023/12/01,read,"Genial"',
     "2,Libro raro,Autor X,,,0,1999,,2024/01/01,to-read,"]
).encode()  # fmt: skip


def upload(client, data=CSV, name="goodreads.csv"):
    return client.post(
        "/importar", files={"archivo": (name, data, "text/csv")}, follow_redirects=False
    )


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def pending_entry(db, user, ident="GR9", title="Libro raro"):
    book = Book(open_library_id=ident, title=title, author="Autor X", year=1999)
    db.add(book)
    db.flush()
    entry = ShelfEntry(
        user_id=user.id, book_id=book.id, state="read", half_stars=8, review="ok",
        imported=True, pending_link=True,
    )  # fmt: skip
    db.add(entry)
    db.flush()
    return entry


def test_signed_out_is_sent_to_login(client):
    for path in ("/importar", "/importar/1", "/importar/pendientes"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/ingresar"


def test_form_explains_how_to_export_and_has_file_input(client, ana):
    html = client.get("/importar").text
    assert 'type="file"' in html and 'name="archivo"' in html and "Goodreads" in html
    assert 'enctype="multipart/form-data"' in html


def test_upload_creates_job_starts_it_and_redirects(app, client, db, ana):
    started = []
    app.dependency_overrides[get_launcher] = lambda: started.append
    response = upload(client)
    job = db.query(ImportJob).one()
    assert response.status_code == 303 and response.headers["location"] == f"/importar/{job.id}"
    assert (job.user_id, job.total, job.status) == (ana.id, 2, "queued")
    assert started == [job.id]


@pytest.mark.parametrize(
    "data,fragment",
    [(b"", "vacío"), (b"a,b\n1,2\n", "Goodreads"), (b"\xff\xfe\x00", "leer")],
)
def test_bad_upload_shows_a_friendly_error_and_creates_nothing(client, db, ana, data, fragment):
    response = upload(client, data)
    assert response.status_code == 400 and fragment in response.text
    assert db.query(ImportJob).count() == 0


def test_second_upload_while_one_is_running_is_refused(client, db, ana):
    upload(client)
    response = upload(client)
    assert response.status_code == 400 and "en curso" in response.text
    assert db.query(ImportJob).count() == 1


def test_status_page_while_running_polls_and_shows_progress(client, db, ana):
    job = ImportJob(user_id=ana.id, status="running", rows=[], total=10, processed=3)
    db.add(job)
    db.flush()
    full = client.get(f"/importar/{job.id}").text
    assert "<html" in full and "3 de 10" in full and 'hx-trigger="every 2s"' in full
    fragment = client.get(f"/importar/{job.id}", headers={"HX-Request": "true"}).text
    assert "<html" not in fragment and "3 de 10" in fragment


def test_status_page_when_done_stops_polling_and_shows_summary(client, db, ana):
    job = ImportJob(
        user_id=ana.id, status="done", rows=[], total=5, processed=5, shelf_read=3,
        shelf_reading=1, shelf_want=1, matched=3, pending=2, existing=1, skipped=1,
    )  # fmt: skip
    db.add(job)
    db.flush()
    html = client.get(f"/importar/{job.id}").text
    assert "every 2s" not in html
    assert "/importar/pendientes" in html and "2 libros" in html
    for number in ("3", "1"):
        assert number in html


def test_failed_job_shows_the_problem(client, db, ana):
    job = ImportJob(user_id=ana.id, status="failed", rows=[], total=5, error="boom")
    db.add(job)
    db.flush()
    assert "No pudimos terminar" in client.get(f"/importar/{job.id}").text


def test_other_readers_job_is_404(client, db, ana):
    other = upsert_google_user(db, "s-pg1", "other@example.com", "Other")
    job = ImportJob(user_id=other.id, status="done", rows=[], total=1)
    db.add(job)
    db.flush()
    assert client.get(f"/importar/{job.id}").status_code == 404
    assert client.get("/importar/99999").status_code == 404


def test_inbox_lists_pending_books_with_search_prefilled(client, db, ana):
    pending_entry(db, ana)
    html = client.get("/importar/pendientes").text
    assert "Libro raro" in html and "Autor X" in html
    assert 'value="Libro raro Autor X"' in html


def test_inbox_search_shows_catalog_results(client, catalog, db, ana):
    entry = pending_entry(db, ana)
    catalog.books = [BookHit("OL77W", "Libro raro", "Autor X", None, 1999)]
    html = client.get("/importar/pendientes", params={"entry": entry.id, "q": "Libro"}).text
    assert 'name="ol_id" value="OL77W"' in html and "Vincular" in html


def test_inbox_search_with_catalog_down_says_so(client, catalog, db, ana):
    entry = pending_entry(db, ana)
    catalog.down = True
    html = client.get("/importar/pendientes", params={"entry": entry.id, "q": "x"}).text
    assert "No pudimos buscar" in html


def test_link_moves_the_entry_and_empties_the_inbox(client, catalog, db, ana):
    entry = pending_entry(db, ana)
    catalog.books = [BookHit("OL77W", "Libro raro", "Autor X", None, 1999)]
    response = client.post(
        f"/importar/pendientes/{entry.id}/vincular", data={"ol_id": "OL77W"}, follow_redirects=False
    )
    assert response.status_code == 303 and response.headers["location"].startswith(
        "/importar/pendientes"
    )
    db.refresh(entry)
    assert entry.book.open_library_id == "OL77W" and entry.pending_link is False


def test_link_when_already_owned_says_the_existing_one_was_kept(client, catalog, db, ana):
    hit = BookHit("OL77W", "Libro raro", "Autor X", None, 1999)
    catalog.books = [hit]
    set_state(db, ana, save_book(db, hit), "reading")
    entry = pending_entry(db, ana)
    response = client.post(
        f"/importar/pendientes/{entry.id}/vincular", data={"ol_id": "OL77W"}, follow_redirects=True
    )
    assert "ya lo tenías" in response.text and db.query(ShelfEntry).count() == 1


def test_link_to_unknown_catalog_book_is_a_friendly_error(client, catalog, db, ana):
    entry = pending_entry(db, ana)
    response = client.post(f"/importar/pendientes/{entry.id}/vincular", data={"ol_id": "OL404W"})
    assert response.status_code == 404
    db.refresh(entry)
    assert entry.pending_link is True


def test_keep_and_remove(client, db, ana):
    keep = pending_entry(db, ana, "GR1", "Uno")
    gone = pending_entry(db, ana, "GR2", "Dos")
    assert (
        client.post(f"/importar/pendientes/{keep.id}/mantener", follow_redirects=False).status_code
        == 303
    )
    assert (
        client.post(f"/importar/pendientes/{gone.id}/quitar", follow_redirects=False).status_code
        == 303
    )
    db.refresh(keep)
    assert keep.pending_link is False and db.get(ShelfEntry, gone.id) is None


def test_cannot_touch_another_readers_inbox(client, catalog, db, ana):
    other = upsert_google_user(db, "s-pg2", "other2@example.com", "Other")
    theirs = pending_entry(db, other, "GR3", "Ajeno")
    for action in ("mantener", "quitar", "vincular"):
        response = client.post(f"/importar/pendientes/{theirs.id}/{action}", data={"ol_id": "x"})
        assert response.status_code == 404
    assert "Ajeno" not in client.get("/importar/pendientes").text


def test_empty_inbox_says_so(client, ana):
    assert "No tenés libros por vincular" in client.get("/importar/pendientes").text


def test_profile_shows_import_link_and_pending_notice_only_to_the_owner(client, db, ana):
    own = client.get("/perfil").text
    assert 'href="/importar"' in own and "por vincular" not in own
    pending_entry(db, ana)
    assert "1 libro por vincular" in client.get("/perfil").text
    other = upsert_google_user(db, "s-pg3", "other3@example.com", "Other")
    html = client.get(f"/u/{other.handle}").text
    assert 'href="/importar"' not in html and "por vincular" not in html


def test_removing_from_the_inbox_asks_first(client, db, ana):
    pending_entry(db, ana)
    assert "return confirm(" in client.get("/importar/pendientes").text
