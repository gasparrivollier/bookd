import httpx
import pytest

from bookd.catalog import BookHit, CatalogUnavailable, OpenLibraryCatalog
from bookd.goodreads import GoodreadsRow
from bookd.importer import match_row


def row(title="Dune (Dune, #1)", author="Frank Herbert", isbn13="9780441172719", isbn10=None):
    return GoodreadsRow("1", title, author, isbn13, isbn10, 1965, "read", 10, None, None, None)


DUNE = BookHit("OL893414W", "Dune", "Frank Herbert", None, 1965)


def test_isbn13_is_tried_first(catalog):
    catalog.isbns["9780441172719"] = DUNE
    assert match_row(catalog, row(), retry_pause=0) == DUNE


def test_isbn10_when_isbn13_is_missing(catalog):
    catalog.isbns["0441172717"] = DUNE
    assert match_row(catalog, row(isbn13=None, isbn10="0441172717"), retry_pause=0) == DUNE


def test_falls_back_to_title_and_author_search(catalog):
    catalog.books = [DUNE]
    assert match_row(catalog, row(isbn13=None), retry_pause=0) == DUNE


def test_sequel_with_a_longer_title_is_not_accepted(catalog):
    catalog.books = [BookHit("OL2W", "Dune Messiah", "Frank Herbert", None, 1969)]
    assert match_row(catalog, row(isbn13=None), retry_pause=0) is None


def test_same_title_by_another_author_is_not_accepted(catalog):
    catalog.books = [BookHit("OL3W", "Dune", "Alguien Más", None, 1999)]
    assert match_row(catalog, row(isbn13=None), retry_pause=0) is None


def test_matching_ignores_accents_and_case(catalog):
    catalog.books = [BookHit("OL4W", "RAYUELA", "Julio Cortázar", None, 1963)]
    r = row("Rayuela: edición crítica", "Julio Cortazar", None)
    assert match_row(catalog, r, retry_pause=0).open_library_id == "OL4W"


def test_no_match_returns_none(catalog):
    assert match_row(catalog, row(isbn13=None), retry_pause=0) is None


def test_catalog_down_returns_none_after_retries(catalog):
    catalog.down = True
    assert match_row(catalog, row(), retry_pause=0) is None
    assert catalog.calls >= 3


def test_open_library_by_isbn_uses_isbn_parameter():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["params"] = dict(request.url.params)
        doc = {"key": "/works/OL893414W", "title": "Dune", "author_name": ["Frank Herbert"]}
        return httpx.Response(200, json={"docs": [doc]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    hit = OpenLibraryCatalog("https://ol.test", client).by_isbn("9780441172719")
    assert hit.open_library_id == "OL893414W" and seen["params"]["isbn"] == "9780441172719"


def test_open_library_by_isbn_none_when_no_docs_and_error_when_down():
    ok = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"docs": []}))
    )
    assert OpenLibraryCatalog("https://ol.test", ok).by_isbn("1") is None
    bad = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(CatalogUnavailable):
        OpenLibraryCatalog("https://ol.test", bad).by_isbn("1")


@pytest.mark.parametrize(
    ("row_title", "row_author", "hit_title", "hit_author"),
    [
        (
            "Tierra y Mar. Una reflexión sobre la historia universal",
            "Carl Schmitt",
            "Tierra y mar",
            "Carl Schmitt",
        ),
        ("Casa tomada [Cuento]", "Julio Cortázar", "Casa tomada y otros cuentos", "Julio Cortázar"),
        (
            "The Myth of Sisyphus, and Other Essays",
            "Albert Camus",
            "The Myth of Sisyphus",
            "Albert Camus",
        ),
        (
            "Technoféodalisme: Critique de l'économie numérique",
            "Cédric Durand",
            "Techno-féodalisme - Critique",
            "Cédric Durand",
        ),
    ],
)
def test_decorated_titles_still_match(catalog, row_title, row_author, hit_title, hit_author):
    hit = BookHit("OL9W", hit_title, hit_author, None, None)
    catalog.books = [hit]
    catalog.search = lambda query: [hit]
    assert match_row(catalog, row(row_title, row_author, None), retry_pause=0) == hit


def test_numbered_title_is_not_cut_to_its_number(catalog):
    hit = BookHit("OL8W", "118", "Otro Autor", None, None)
    catalog.search = lambda query: [hit]
    r = row("118. El universo en una tabla", "El Gato y la Caja", None)
    assert match_row(catalog, r, retry_pause=0) is None
