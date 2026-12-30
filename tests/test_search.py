from bookd.catalog import BookHit


def sign_in(client):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})


def test_search_page_lists_books(client, catalog):
    catalog.books = [BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)]
    sign_in(client)
    html = client.get("/buscar", params={"q": "rayuela"}).text
    assert "Rayuela" in html and "Julio Cortázar" in html
    assert 'href="/libro/OL1W"' in html


def test_search_without_query_shows_form_only(client, catalog):
    sign_in(client)
    response = client.get("/buscar")
    assert response.status_code == 200 and 'name="q"' in response.text


def test_search_page_when_catalog_down_shows_message(client, catalog):
    catalog.down = True
    sign_in(client)
    response = client.get("/buscar", params={"q": "rayuela"})
    assert response.status_code == 200
    assert "No pudimos buscar libros ahora. Probá de nuevo en un rato." in response.text


def test_missing_author_and_cover_use_placeholders(client, catalog):
    catalog.books = [BookHit("OL2W", "Sin datos", None, None, None)]
    sign_in(client)
    html = client.get("/buscar", params={"q": "sin"}).text
    assert "Autor desconocido" in html and "placeholder" in html


def test_search_requires_sign_in(client):
    assert client.get("/buscar", follow_redirects=False).status_code == 303


def test_search_page_has_no_page_title(client):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    html = client.get("/buscar").text
    assert "<h1" not in html
    assert 'type="search"' in html
