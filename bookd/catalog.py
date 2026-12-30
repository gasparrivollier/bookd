from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from bookd.config import get_settings
from bookd.models import Book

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


@lru_cache
def _client() -> httpx.Client:
    return httpx.Client(timeout=5.0, headers={"User-Agent": "Litterato/0.1"})


def get_catalog() -> Catalog:
    settings = get_settings()
    if settings.app_env == "test":
        from bookd.testing_catalog import StaticCatalog

        return StaticCatalog()
    return OpenLibraryCatalog(settings.open_library_base_url, _client())


def save_book(db: Session, hit: BookHit) -> Book:
    """Copy a catalog book into our database the first time someone uses it."""
    book = db.scalar(select(Book).where(Book.open_library_id == hit.open_library_id))
    if book is None:
        book = Book(
            open_library_id=hit.open_library_id,
            title=hit.title,
            author=hit.author,
            cover_url=hit.cover_url,
            year=hit.year,
        )
        db.add(book)
        db.flush()
    return book
