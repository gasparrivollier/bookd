"""Importing a Goodreads library: matching rows to the catalog and running the job."""

import time

from bookd.catalog import BookHit, Catalog, CatalogUnavailable
from bookd.goodreads import GoodreadsRow, search_title
from bookd.text import fold

ATTEMPTS = 3  # one try plus two retries


def _retry(call, retry_pause: float):
    for attempt in range(ATTEMPTS):
        try:
            return call()
        except CatalogUnavailable:
            if attempt == ATTEMPTS - 1:
                return None
            time.sleep(retry_pause)


def _same_book(row: GoodreadsRow, hit: BookHit) -> bool:
    """Same title (ignoring accents, case, subtitles) and a shared author surname."""
    wanted = fold(search_title(row.title))
    if wanted != fold(search_title(hit.title)):
        return False
    if row.author and hit.author:
        return fold(row.author.split()[-1]) in fold(hit.author)
    return True


def match_row(catalog: Catalog, row: GoodreadsRow, retry_pause: float = 0.5) -> BookHit | None:
    """The catalog book for this row, or None (not found, or the catalog kept failing)."""
    for isbn in (row.isbn13, row.isbn10):
        if isbn:
            hit = _retry(lambda isbn=isbn: catalog.by_isbn(isbn), retry_pause)
            if hit:
                return hit
    title = search_title(row.title)
    for query in (title, f"{title} {row.author}" if row.author else None):
        if not query:
            continue
        hits = _retry(lambda query=query: catalog.search(query), retry_pause) or []
        for hit in hits:
            if _same_book(row, hit):
                return hit
    return None
