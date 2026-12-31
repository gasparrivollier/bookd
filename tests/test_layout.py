import re

from bookd.templating import stars


def sign_in(client):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})


def test_bottom_bar_has_four_tabs_in_order(client):
    sign_in(client)
    html = client.get("/").text
    labels = re.findall(
        r'<a class="tab[^"]*" href="([^"]+)"[^>]*>\s*<i[^>]*></i>\s*<span>([^<]+)</span>\s*</a>',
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


def test_fonts_and_icons_are_self_hosted(client):
    for path in (
        "/static/fonts/inter.woff2",
        "/static/fonts/newsreader.woff2",
        "/static/fonts/newsreader-italic.woff2",
        "/static/icons/house.svg",
        "/static/icons/house-fill.svg",
    ):
        assert client.get(path).status_code == 200, path


def test_theme_script_runs_before_stylesheet(client):
    sign_in(client)
    html = client.get("/").text
    script = html.index("localStorage")
    assert script < html.index("/static/style.css")


def test_no_third_party_requests(client):
    sign_in(client)
    html = client.get("/").text + client.get("/static/style.css").text
    assert "googleapis" not in html and "jsdelivr" not in html and "unpkg" not in html


def test_stars_filter():
    assert stars(2) == "★"
    assert stars(9) == "★★★★½"
    assert stars(1) == "½"
    assert stars(10) == "★★★★★"
    assert stars(None) == ""


def test_login_page_is_just_logo_name_and_google_button(client):
    html = client.get("/ingresar").text
    assert 'href="/auth/google"' in html and "Litterato" in html
    body = html.split("<main>")[1].split("</main>")[0]
    assert "<p" not in body and "Sin contraseñas" not in body and "Llevá la cuenta" not in body


def test_privacy_says_who_can_see_your_shelf(client):
    html = client.get("/privacidad").text
    assert "Google Books" in html and "con sesión" in html and "con quien elijas" not in html
