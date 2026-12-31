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


def test_composite_ignores_secondary_when_primary_has_enough():
    primary, secondary = Stub(hits(5)), Stub(hits(3, "GB"))
    # Google is asked in parallel to save time, but its answer is not used
    assert [h.open_library_id for h in CompositeCatalog(primary, secondary).search("q")] == [
        f"OL{i}" for i in range(5)
    ]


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


def test_get_borrows_a_cover_from_the_other_source_when_missing():
    bare = BookHit("OL9W", "Dune", "Frank Herbert", None, 1965)
    other = BookHit("GB9", "dune", "Frank Herbert", "https://c/gb.jpg", None)
    unrelated = BookHit("GB8", "Dune Messiah", "Frank Herbert", "https://c/x.jpg", None)
    ol, gb = Stub(by_id=bare), Stub([unrelated, other])
    got = CompositeCatalog(ol, gb).get("OL9W")
    assert got == BookHit("OL9W", "Dune", "Frank Herbert", "https://c/gb.jpg", 1965)


def test_google_cover_wins_over_open_library_when_both_have_one():
    ol_hit = BookHit(
        "OL9W", "Dune", "Frank Herbert", "https://covers.openlibrary.org/b/id/1-M.jpg", None
    )
    other = BookHit("GB9", "Dune", "Frank Herbert", "https://books.google.com/g.jpg", None)
    got = CompositeCatalog(Stub(by_id=ol_hit), Stub([other])).get("OL9W")
    assert got == BookHit("OL9W", "Dune", "Frank Herbert", "https://books.google.com/g.jpg", None)


def test_open_library_cover_stays_when_google_does_not_have_the_book_or_is_down():
    ol_hit = BookHit(
        "OL9W", "Dune", "Frank Herbert", "https://covers.openlibrary.org/b/id/1-M.jpg", None
    )
    assert CompositeCatalog(Stub(by_id=ol_hit), Stub([])).get("OL9W") == ol_hit
    assert CompositeCatalog(Stub(by_id=ol_hit), Stub(down=True)).get("OL9W") == ol_hit


def test_a_google_book_with_a_cover_is_not_searched_again():
    hit = BookHit("GB9", "Dune", "Frank Herbert", "https://books.google.com/g.jpg", None)
    ol, gb = Stub([]), Stub(by_id=hit)
    assert CompositeCatalog(ol, gb).get("GB9") == hit and ol.calls == 0


def test_get_keeps_the_book_without_cover_when_nobody_has_one_or_the_other_is_down():
    bare = BookHit("GB9", "Dune", "Frank Herbert", None, None)
    nothing = Stub([BookHit("OL1", "Dune", "Frank Herbert", None, None)])
    assert CompositeCatalog(nothing, Stub(by_id=bare)).get("GB9") == bare
    assert CompositeCatalog(Stub(down=True), Stub(by_id=bare)).get("GB9") == bare


def test_composite_get_routes_by_prefix_and_isbn_falls_back():
    ol_hit = BookHit("OL1W", "Uno", None, "https://c/ol.jpg", None)
    gb_hit = BookHit("GBabc", "Dos", None, "https://c/gb.jpg", None)
    ol, gb = Stub(by_id=ol_hit), Stub(by_id=gb_hit)
    composite = CompositeCatalog(ol, gb)
    assert composite.get("GBabc") == gb_hit and ol.calls == 0
    assert composite.get("OL1W") == ol_hit
    assert CompositeCatalog(Stub(), Stub(hits(1, "GB"))).by_isbn("1").open_library_id == "GB0"


def test_composite_asks_both_catalogs_at_once():
    import threading

    barrier = threading.Barrier(2, timeout=2)

    class Waits(Stub):
        def search(self, query):
            barrier.wait()  # only passes if the other catalog is being asked at the same time
            return super().search(query)

    result = CompositeCatalog(
        Waits(hits(1)), Waits([BookHit("GB0", "Otro", None, None, None)])
    ).search("q")
    assert len(result) == 2


def test_cached_catalog_repeats_without_asking_again_and_never_caches_failures():
    from bookd.catalog import CachedCatalog

    inner = Stub(hits(2))
    calls = []
    real = inner.search
    inner.search = lambda q: (calls.append(q), real(q))[1]
    cached = CachedCatalog(inner)
    assert cached.search("Rayuela") == cached.search("  rayuela ")
    assert len(calls) == 1

    down = CachedCatalog(Stub(down=True))
    for _ in range(2):
        with pytest.raises(CatalogUnavailable):
            down.search("x")


def test_composite_does_not_wait_for_secondary_when_primary_is_enough():
    import threading
    import time

    release = threading.Event()

    class Slow(Stub):
        def search(self, query):
            release.wait(5)
            return super().search(query)

    start = time.monotonic()
    result = CompositeCatalog(Stub(hits(5)), Slow(hits(3, "GB"))).search("q")
    elapsed = time.monotonic() - start
    release.set()
    assert len(result) == 5 and elapsed < 1
