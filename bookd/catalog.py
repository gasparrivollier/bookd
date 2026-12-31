import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from bookd.config import get_settings
from bookd.models import Book
from bookd.text import fold

COVERS_URL = "https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
FIELDS = "key,title,author_name,cover_i,first_publish_year"


class CatalogUnavailable(Exception):
    """Open Library did not answer in time or answered with an error."""


@dataclass(frozen=True)
class BookHit:
    open_library_id: str
    title: str
    author: str | None
    cover_url: str | None
    year: int | None


class Catalog(Protocol):
    def search(self, query: str) -> list[BookHit]: ...

    def get(self, open_library_id: str) -> BookHit | None: ...

    def by_isbn(self, isbn: str) -> BookHit | None: ...


class OpenLibraryCatalog:
    def __init__(self, base_url: str, client: httpx.Client):
        self.base_url = base_url.rstrip("/")
        self.client = client

    def _query(self, q: str | None, limit: int, **extra: str) -> list[BookHit]:
        params = {"limit": limit, "fields": FIELDS, **extra}
        if q is not None:
            params["q"] = q
        try:
            response = self.client.get(f"{self.base_url}/search.json", params=params)
            response.raise_for_status()
            docs = response.json().get("docs", [])
        except (httpx.HTTPError, ValueError) as exc:
            raise CatalogUnavailable(str(exc)) from exc
        return [_to_hit(doc) for doc in docs if doc.get("key") and doc.get("title")]

    def search(self, query: str) -> list[BookHit]:
        if not query.strip():
            return []
        return self._query(query.strip(), limit=20)

    def get(self, open_library_id: str) -> BookHit | None:
        hits = self._query(f"key:/works/{open_library_id}", limit=1)
        return hits[0] if hits else None

    def by_isbn(self, isbn: str) -> BookHit | None:
        hits = self._query(None, limit=1, isbn=isbn)
        return hits[0] if hits else None


def _to_hit(doc: dict) -> BookHit:
    authors = doc.get("author_name") or []
    cover_id = doc.get("cover_i")
    return BookHit(
        open_library_id=doc["key"].rsplit("/", 1)[-1],
        title=doc["title"],
        author=authors[0] if authors else None,
        cover_url=COVERS_URL.format(cover_id=cover_id) if cover_id else None,
        year=doc.get("first_publish_year"),
    )


GOOGLE_PREFIX = "GB"
GOOGLE_FIELDS = "items(id,volumeInfo(title,authors,publishedDate,imageLinks/thumbnail))"
THIN_RESULTS = 5  # fewer hits than this and we also ask the second catalog


class GoogleBooksCatalog:
    """Google Books: much better coverage of Spanish and small-press titles than Open Library."""

    def __init__(self, base_url: str, api_key: str, client: httpx.Client):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.client = client

    def _get(self, path: str, **params: str | int) -> dict | None:
        try:
            response = self.client.get(
                f"{self.base_url}{path}", params={"key": self.api_key, **params}
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise CatalogUnavailable(str(exc)) from exc

    def _volumes(self, q: str, limit: int) -> list[BookHit]:
        body = self._get("/volumes", q=q, maxResults=limit, printType="books", fields=GOOGLE_FIELDS)
        hits = [_google_hit(item) for item in (body or {}).get("items", [])]
        return [hit for hit in hits if hit]

    def search(self, query: str) -> list[BookHit]:
        if not query.strip():
            return []
        return self._volumes(query.strip(), 20)

    def get(self, open_library_id: str) -> BookHit | None:
        if not open_library_id.startswith(GOOGLE_PREFIX):
            return None
        item = self._get(f"/volumes/{open_library_id[len(GOOGLE_PREFIX) :]}")
        return _google_hit(item) if item else None

    def by_isbn(self, isbn: str) -> BookHit | None:
        hits = self._volumes(f"isbn:{isbn}", 1)
        return hits[0] if hits else None


def _google_hit(item: dict) -> BookHit | None:
    info = item.get("volumeInfo") or {}
    if not item.get("id") or not info.get("title"):
        return None
    authors = info.get("authors") or []
    cover = (info.get("imageLinks") or {}).get("thumbnail")
    year = str(info.get("publishedDate") or "")[:4]
    return BookHit(
        open_library_id=f"{GOOGLE_PREFIX}{item['id']}",
        title=info["title"],
        author=authors[0] if authors else None,
        cover_url=cover.replace("http://", "https://") if cover else None,
        year=int(year) if year.isdigit() else None,
    )


def cover_source_of(cover_url: str | None) -> str | None:
    """Which catalog a cover picture came from, read from its address."""
    if not cover_url:
        return None
    return "openlibrary" if cover_url.startswith("https://covers.openlibrary.org/") else "google"


def _same_hit(a: BookHit, b: BookHit) -> bool:
    return fold(a.title) == fold(b.title) and fold(a.author or "") == fold(b.author or "")


class CompositeCatalog:
    """Open Library first; Google Books fills in when it comes back thin or empty."""

    def __init__(self, primary: Catalog, secondary: Catalog):
        self.primary = primary
        self.secondary = secondary

    def search(self, query: str) -> list[BookHit]:
        # Both catalogs are asked at once: waiting for Open Library to answer thin before
        # even asking Google doubled the wait. Google's answer is only used when needed.
        pool = ThreadPoolExecutor(max_workers=2)
        try:
            primary_job = pool.submit(self.primary.search, query)
            secondary_job = pool.submit(self.secondary.search, query)
            try:
                hits = primary_job.result()
                primary_down = False
            except CatalogUnavailable:
                hits, primary_down = [], True
            if len(hits) >= THIN_RESULTS:
                return hits
            try:
                extra = secondary_job.result()
            except CatalogUnavailable:
                if primary_down:
                    raise
                return hits
        finally:
            pool.shutdown(wait=False)  # an answer we no longer need must not hold up the reply
        return hits + [e for e in extra if not any(_same_hit(e, h) for h in hits)]

    def get(self, open_library_id: str) -> BookHit | None:
        from_google = open_library_id.startswith(GOOGLE_PREFIX)
        source, other = (
            (self.secondary, self.primary) if from_google else (self.primary, self.secondary)
        )
        hit = source.get(open_library_id)
        if hit is None or (from_google and hit.cover_url):
            return hit
        # Google's covers come from the publishers and Open Library's are edited like a wiki
        # (sometimes wrong): a Google cover wins; Open Library's is used only when Google has
        # none, and it gets flagged for review (see bookd/cover_review.py).
        try:
            candidates = other.search(f"{hit.title} {hit.author or ''}".strip())
        except CatalogUnavailable:
            return hit
        for candidate in candidates:
            if candidate.cover_url and _same_hit(candidate, hit):
                if from_google or cover_source_of(candidate.cover_url) == "google":
                    return replace(hit, cover_url=candidate.cover_url)
        return hit

    def by_isbn(self, isbn: str) -> BookHit | None:
        try:
            hit = self.primary.by_isbn(isbn)
        except CatalogUnavailable:
            return self.secondary.by_isbn(isbn)  # raises too if Google is also down
        return hit or self.secondary.by_isbn(isbn)


class CachedCatalog:
    """Remembers successful searches for a few minutes: repeats and typo retries are instant."""

    def __init__(self, inner: Catalog, ttl: float = 600.0, max_size: int = 500):
        self.inner, self.ttl, self.max_size = inner, ttl, max_size
        self._searches: dict[str, tuple[float, list[BookHit]]] = {}
        self._books: dict[str, tuple[float, BookHit]] = {}

    def search(self, query: str) -> list[BookHit]:
        key = fold(query.strip())
        cached = self._searches.get(key)
        if cached and time.monotonic() - cached[0] < self.ttl:
            return cached[1]
        hits = self.inner.search(query)  # a CatalogUnavailable is never cached
        if len(self._searches) >= self.max_size:
            self._searches.pop(next(iter(self._searches)))
        self._searches[key] = (time.monotonic(), hits)
        return hits

    def get(self, open_library_id: str) -> BookHit | None:
        cached = self._books.get(open_library_id)
        if cached and time.monotonic() - cached[0] < self.ttl:
            return cached[1]
        hit = self.inner.get(open_library_id)  # a miss or an outage is never cached
        if hit is not None:
            if len(self._books) >= self.max_size:
                self._books.pop(next(iter(self._books)))
            self._books[open_library_id] = (time.monotonic(), hit)
        return hit

    def by_isbn(self, isbn: str) -> BookHit | None:
        return self.inner.by_isbn(isbn)


@lru_cache
def _client() -> httpx.Client:
    return httpx.Client(timeout=4.0, headers={"User-Agent": "Litterato/0.1"})


def get_catalog() -> Catalog:
    settings = get_settings()
    if settings.app_env == "test":
        from bookd.testing_catalog import StaticCatalog

        return StaticCatalog()
    return _live_catalog()


@lru_cache
def _live_catalog() -> Catalog:
    """One instance for the whole process, so the search cache outlives a request."""
    settings = get_settings()
    open_library = OpenLibraryCatalog(settings.open_library_base_url, _client())
    if not settings.google_books_api_key:
        return CachedCatalog(open_library)
    google = GoogleBooksCatalog(
        settings.google_books_base_url, settings.google_books_api_key, _client()
    )
    return CachedCatalog(CompositeCatalog(open_library, google))


def save_book(db: Session, hit: BookHit) -> Book:
    """Copy a catalog book into our database the first time someone uses it."""
    book = db.scalar(select(Book).where(Book.open_library_id == hit.open_library_id))
    if book is None:
        book = Book(
            open_library_id=hit.open_library_id,
            title=hit.title,
            author=hit.author,
            cover_url=hit.cover_url,
            cover_source=cover_source_of(hit.cover_url),
            year=hit.year,
        )
        db.add(book)
        db.flush()
    return book


def dedupe(hits: list[BookHit]) -> list[BookHit]:
    """One entry per title and author, in the same order: the first with a cover, if any."""
    kept: dict[tuple[str, str], BookHit] = {}
    for hit in hits:
        key = (fold(hit.title), fold(hit.author or ""))
        if key not in kept or (hit.cover_url and not kept[key].cover_url):
            kept[key] = hit
    return list(kept.values())


def find_hit(db: Session, catalog: Catalog, open_library_id: str) -> Book | BookHit | None:
    """The book we already saved, else what the catalog knows. Raises CatalogUnavailable."""
    book = db.scalar(select(Book).where(Book.open_library_id == open_library_id))
    return book if book is not None else catalog.get(open_library_id)
