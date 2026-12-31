import json
from pathlib import Path

import httpx
import pytest

from bookd.catalog import (
    BookHit,
    CachedCatalog,
    CatalogUnavailable,
    OpenLibraryCatalog,
    dedupe,
    save_book,
)

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "openlibrary_search.json").read_text())


def catalog_with(handler) -> OpenLibraryCatalog:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenLibraryCatalog("https://ol.test", client)


def test_openlibrary_parses_search_response():
    hits = catalog_with(lambda request: httpx.Response(200, json=FIXTURE)).search("cien")
    assert hits[0] == BookHit(
        open_library_id="OL274505W",
        title="Cien años de soledad",
        author="Gabriel García Márquez",
        cover_url="https://covers.openlibrary.org/b/id/12627383-M.jpg",
        year=1967,
    )
    assert hits[1].author is None and hits[1].cover_url is not None
    assert hits[2].cover_url is None and hits[2].year == 1963


def test_openlibrary_empty_query_makes_no_request():
    def handler(request):
        raise AssertionError("no request expected")

    assert catalog_with(handler).search("   ") == []


def test_openlibrary_timeout_raises_unavailable():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(CatalogUnavailable):
        catalog_with(handler).search("cien")


def test_openlibrary_server_error_raises_unavailable():
    with pytest.raises(CatalogUnavailable):
        catalog_with(lambda request: httpx.Response(503)).search("cien")


def test_openlibrary_get_by_id_and_missing():
    found = catalog_with(lambda r: httpx.Response(200, json=FIXTURE)).get("OL274505W")
    assert found is not None and found.title == "Cien años de soledad"
    empty = catalog_with(lambda r: httpx.Response(200, json={"docs": []})).get("OL9W")
    assert empty is None


def test_save_book_is_idempotent(db):
    hit = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)
    first, second = save_book(db, hit), save_book(db, hit)
    assert first.id == second.id


def test_dedupe_keeps_the_entry_with_a_cover():
    plain = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)
    covered = BookHit("OL2W", "RAYUELA", "Julio Cortazar", "https://example.com/c.jpg", 1970)
    other = BookHit("OL3W", "Rayuela", "Otra Persona", None, 2000)
    assert dedupe([plain, other, covered]) == [covered, other]


def test_cached_catalog_asks_for_a_book_once():
    class Counting:
        calls = 0

        def get(self, open_library_id):
            self.calls += 1
            return BookHit(open_library_id, "Rayuela", None, None, None)

    inner = Counting()
    cached = CachedCatalog(inner)
    assert cached.get("OL1W") == cached.get("OL1W") and inner.calls == 1
