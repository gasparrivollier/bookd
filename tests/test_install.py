import re
import struct
from pathlib import Path

import pytest
from sqlalchemy import select

from bookd.models import User

STATIC = Path(__file__).parent.parent / "bookd" / "static"


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    return struct.unpack(">II", data[16:24])


def test_manifest_is_served_as_a_web_manifest(client):
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    manifest = response.json()
    assert manifest["name"] == "Litterato" and manifest["short_name"] == "Litterato"
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/" and manifest["scope"] == "/"
    assert manifest["theme_color"] == "#2F6B4F"
    assert manifest["lang"] == "es"


def test_manifest_icons_exist_with_their_declared_sizes(client):
    icons = client.get("/manifest.webmanifest").json()["icons"]
    assert {(i["sizes"], i.get("purpose", "any")) for i in icons} == {
        ("192x192", "any"),
        ("512x512", "any"),
        ("192x192", "maskable"),
        ("512x512", "maskable"),
    }
    for icon in icons:
        response = client.get(icon["src"])
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
        width, height = map(int, icon["sizes"].split("x"))
        assert png_size(STATIC / icon["src"].removeprefix("/static/")) == (width, height)


def test_apple_touch_icon_is_180_square_and_opaque():
    path = STATIC / "app" / "apple-touch-icon.png"
    assert png_size(path) == (180, 180)
    assert path.read_bytes()[25] == 2  # colour type 2 = RGB, no alpha channel


def test_every_page_links_the_manifest_and_icons(client):
    html = client.get("/ingresar").text
    assert '<link rel="manifest" href="/manifest.webmanifest">' in html
    assert '<meta name="theme-color" content="#2F6B4F">' in html
    assert 'rel="apple-touch-icon" href="/static/app/apple-touch-icon.png"' in html
    assert 'name="apple-mobile-web-app-capable" content="yes"' in html
    assert 'name="apple-mobile-web-app-title" content="Litterato"' in html


def test_install_script_loads_before_the_page_so_it_can_catch_the_event(client):
    html = client.get("/ingresar").text
    head = html[: html.index("</head>")]
    assert re.search(r'<script src="/static/install\.js"></script>', head)  # not deferred
    script = (STATIC / "install.js").read_text()
    assert "beforeinstallprompt" in script and "appinstalled" in script
    assert "display-mode: standalone" in script and "install_banner_dismissed" in script


def test_home_has_a_hidden_install_banner_for_the_first_login(client, ana):
    html = client.get("/").text
    banner = re.search(r"<aside[^>]*data-install-banner[^>]*>", html)
    assert banner and " hidden" in banner.group(0)
    assert "Tené Litterato a un toque" in html and "Agregala a tu pantalla de inicio." in html
    assert "data-install-action" in html and "data-install-dismiss" in html


def test_ios_steps_dialog_is_available_on_signed_in_pages(client, ana):
    html = client.get("/").text
    assert 'id="install-ios"' in html
    for step in ("Tocá el botón Compartir", "Agregar a pantalla de inicio", "Tocá Agregar"):
        assert step in html


def test_profile_offers_install_in_settings_hidden_until_installable(client, ana):
    html = client.get("/perfil").text
    button = re.search(r"<button[^>]*data-install-settings[^>]*>", html)
    assert button and " hidden" in button.group(0) and "data-install-action" in button.group(0)
    assert "Instalar la app" in html


def test_login_page_does_not_show_the_banner(client):
    assert "data-install-banner" not in client.get("/ingresar").text
