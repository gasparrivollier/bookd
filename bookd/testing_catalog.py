import time

from bookd.catalog import BookHit, CatalogUnavailable
from bookd.text import fold

BOOKS = [
    BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963),
    BookHit("OL2W", "Pedro Páramo", "Juan Rulfo", None, 1955),
    BookHit("OL3W", "Cien años de soledad", "Gabriel García Márquez", None, 1967),
]


# Listed by `search` but unknown to `get`, like an entry the catalog dropped in between.
VANISHING = BookHit("OL9W", "Libro que desaparece", "Nadie", None, 2000)


class StaticCatalog:
    """Fixed catalog used when APP_ENV=test, so end-to-end runs never touch Open Library."""

    def search(self, query: str) -> list[BookHit]:
        if query == "!caido":
            raise CatalogUnavailable("down on purpose")
        if query == "!lento":
            time.sleep(2)
            return list(BOOKS)
        needle = fold(query)
        return [b for b in [*BOOKS, VANISHING] if needle and needle in fold(b.title)]

    def get(self, open_library_id: str) -> BookHit | None:
        return next((b for b in BOOKS if b.open_library_id == open_library_id), None)

    def by_isbn(self, isbn: str) -> BookHit | None:
        return None
