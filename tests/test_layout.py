import re

from bookd.templating import stars


def sign_in(client):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})


def test_bottom_bar_has_four_tabs_in_order(client):
    sign_in(client)
    html = client.get("/").text
    labels = re.findall(
        r'<a class="tab[^"]*" href="([^"]+)"[^>]*>\s*<span[^>]*>[^<]*</span>\s*([^<]+?)\s*</a>',
        html,
    )
    assert [(href, label) for href, label in labels] == [
        ("/", "Inicio"),
        ("/buscar", "Buscar"),
        ("/club", "Club"),
        ("/perfil", "Perfil"),
    ]


def test_active_tab_marked(client):
    sign_in(client)
    html = client.get("/").text
    assert html.count('aria-current="page"') == 1
    assert re.search(r'href="/"[^>]*aria-current="page"', html)


def test_login_page_has_no_bottom_bar(client):
    assert 'class="tabbar"' not in client.get("/ingresar").text


def test_static_assets_served(client):
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/htmx.min.js").status_code == 200


def test_stars_filter():
    assert stars(2) == "★"
    assert stars(9) == "★★★★½"
    assert stars(1) == "½"
    assert stars(10) == "★★★★★"
    assert stars(None) == ""
