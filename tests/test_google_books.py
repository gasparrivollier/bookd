import httpx
import pytest

from bookd.catalog import BookHit, CatalogUnavailable, CompositeCatalog, GoogleBooksCatalog

VOLUME = {
    "id": "abc123XYZ_-9",
    "volumeInfo": {
        "title": "La clase de griego",
        "authors": ["Han Kang"],
        "publishedDate": "2023-05-01",
        "imageLinks": {"thumbnail": "http://books.google.com/x?zoom=1"},
    },
}


def google(handler) -> GoogleBooksCatalog:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GoogleBooksCatalog("https://gb.test", "KEY", client)


def test_search_parses_volumes_and_sends_key():
    seen = {}

    def handler(request):
        seen.update(request.url.params)
        return httpx.Response(200, json={"items": [VOLUME, {"id": "x", "volumeInfo": {}}]})

    hits = google(handler).search("griego")
    assert hits == [
        BookHit(
            "GBabc123XYZ_-9",
            "La clase de griego",
            "Han Kang",
            "https://books.google.com/x?zoom=1",
            2023,
        )
    ]
    assert seen["key"] == "KEY" and seen["q"] == "griego"


def test_get_only_answers_google_ids():
    def handler(request):
        assert request.url.path.endswith("/volumes/abc123XYZ_-9")
        return httpx.Response(200, json=VOLUME)

    assert google(handler).get("GBabc123XYZ_-9").title == "La clase de griego"
    assert google(lambda r: httpx.Response(404)).get("GBnope") is None
    assert google(lambda r: 1 / 0).get("OL1W") is None


def test_by_isbn_uses_isbn_query():
    seen = {}

    def handler(request):
        seen.update(request.url.params)
        return httpx.Response(200, json={"items": [VOLUME]})

    assert google(handler).by_isbn("9786073102216").title == "La clase de griego"
    assert seen["q"] == "isbn:9786073102216"


def test_outage_raises_unavailable():
    with pytest.raises(CatalogUnavailable):
        google(lambda r: httpx.Response(429)).search("x")


class Stub:
    def __init__(self, hits=(), down=False, by_id=None):
        self.hits, self.down, self.by_id = list(hits), down, by_id
        self.calls = 0

    def _check(self):
        self.calls += 1
        if self.down:
            raise CatalogUnavailable("down")

    def search(self, query):
        self._check()
        return self.hits

    def get(self, i):
        self._check()
        return self.by_id

    def by_isbn(self, isbn):
        self._check()
        return self.hits[0] if self.hits else None


def hits(n, prefix="OL"):
    return [BookHit(f"{prefix}{i}", f"T{i}", None, None, None) for i in range(n)]


def test_composite_skips_secondary_when_primary_has_enough():
    primary, secondary = Stub(hits(5)), Stub(hits(3, "GB"))
    assert len(CompositeCatalog(primary, secondary).search("q")) == 5
    assert secondary.calls == 0


def test_composite_adds_secondary_when_primary_is_thin_without_duplicates():
    primary = Stub([BookHit("OL1", "Dune", "Frank Herbert", None, None)])
    dup = BookHit("GB1", "dune", "Frank Herbert", None, None)
    extra = BookHit("GB2", "Otro", None, None, None)
    result = CompositeCatalog(primary, Stub([dup, extra])).search("q")
    assert [h.open_library_id for h in result] == ["OL1", "GB2"]


def test_composite_survives_one_source_down_but_not_both():
    only_google = CompositeCatalog(Stub(down=True), Stub(hits(2, "GB")))
    assert len(only_google.search("q")) == 2
    only_ol = CompositeCatalog(Stub(hits(1)), Stub(down=True))
    assert len(only_ol.search("q")) == 1
    with pytest.raises(CatalogUnavailable):
        CompositeCatalog(Stub(down=True), Stub(down=True)).search("q")


def test_composite_get_routes_by_prefix_and_isbn_falls_back():
    ol, gb = Stub(by_id="OL"), Stub(by_id="GB")
    composite = CompositeCatalog(ol, gb)
    assert composite.get("GBabc") == "GB" and ol.calls == 0
    assert composite.get("OL1W") == "OL" and gb.calls == 1
    assert CompositeCatalog(Stub(), Stub(hits(1, "GB"))).by_isbn("1").open_library_id == "GB0"
