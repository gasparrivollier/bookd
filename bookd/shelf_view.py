"""Sorting and filtering of a reader's shelf tabs (read / want)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from bookd import clock
from bookd.models import ShelfEntry
from bookd.text import fold

# (key, label, tabs where it applies)
SORTS = (
    ("leida", "Fecha leída (reciente)", ("read",)),
    ("leida_asc", "Fecha leída (antigua)", ("read",)),
    ("agregada", "Fecha agregada (reciente)", ("read", "want")),
    ("agregada_asc", "Fecha agregada (antigua)", ("read", "want")),
    ("mi_puntaje", "Mi puntaje", ("read",)),
    ("general", "Rating general", ("read", "want")),
    ("autor", "Autor A-Z", ("read", "want")),
    ("titulo", "Título A-Z", ("read", "want")),
)
DEFAULT_SORT = {"read": "leida", "want": "agregada"}
MY_RATINGS = (("5", "5★"), ("4", "4★ o más"), ("3", "3★ o más"), ("sin", "Sin puntaje"))
GENERAL_RATINGS = (("4", "4★ o más"), ("3", "3★ o más"), ("sin", "Sin rating"))
MIN_HALF_STARS = {"5": 10, "4": 8, "3": 6}


@dataclass
class ShelfView:
    entries: list[ShelfEntry]
    total: int
    controls: bool
    sort: str = ""
    sorts: list[tuple[str, str]] = field(default_factory=list)
    my_ratings: tuple = ()
    my_rating: str = ""
    general_ratings: tuple = ()
    general_rating: str = ""
    year_read: int | None = None
    years_read: list[int] = field(default_factory=list)
    year_added: int | None = None
    years_added: list[int] = field(default_factory=list)
    author: str = ""
    authors: list[str] = field(default_factory=list)
    q: str = ""
    favorites_only: bool = False
    filtered: bool = False
    active_filters: int = 0
    sort_label: str = ""


def _read_on(entry: ShelfEntry) -> datetime:
    return (entry.read_at or entry.updated_at).astimezone(clock.LOCAL)


def _added_year(entry: ShelfEntry) -> int:
    return entry.added_at.astimezone(clock.LOCAL).year


def _passes_min(half_stars: float | None, choice: str) -> bool:
    if choice == "sin":
        return half_stars is None
    return choice not in MIN_HALF_STARS or (half_stars or 0) >= MIN_HALF_STARS[choice]


def _year(params: Mapping[str, str], key: str, options: list[int]) -> int | None:
    raw = params.get(key, "")
    return int(raw) if raw.isdigit() and int(raw) in options else None


def build_view(
    entries: list[ShelfEntry],
    estado: str,
    params: Mapping[str, str],
    general: Mapping[int, float] | None = None,
) -> ShelfView:
    """The shelf tab as the reader asked for it. Unknown or irrelevant parameters are ignored.

    `general` maps book id -> average half-stars given by all readers.
    """
    if estado not in DEFAULT_SORT:
        return ShelfView(entries=list(entries), total=len(entries), controls=False)
    general = general or {}
    is_read = estado == "read"
    ordered = sorted(entries, key=lambda e: e.added_at, reverse=True)

    years_added = sorted({_added_year(e) for e in ordered}, reverse=True)
    years_read = sorted({_read_on(e).year for e in ordered}, reverse=True) if is_read else []
    authors = sorted({e.book.author for e in ordered if e.book.author}, key=fold)
    sorts = [(key, label) for key, label, tabs in SORTS if estado in tabs]

    sort = params.get("orden", "")
    if sort not in {key for key, _ in sorts}:
        sort = DEFAULT_SORT[estado]
    my_rating = params.get("puntaje", "") if is_read else ""
    if my_rating not in {key for key, _ in MY_RATINGS}:
        my_rating = ""
    general_rating = params.get("general", "")
    if general_rating not in {key for key, _ in GENERAL_RATINGS}:
        general_rating = ""
    year_read = _year(params, "anio", years_read)
    year_added = _year(params, "agregado", years_added)
    author = params.get("autor", "") if params.get("autor") in authors else ""
    q = fold(params.get("q", "")[:100])
    favorites_only = params.get("favoritos") == "1"

    def keep(e: ShelfEntry) -> bool:
        if favorites_only and not e.favorite:
            return False
        if my_rating and not _passes_min(e.half_stars, my_rating):
            return False
        if general_rating and not _passes_min(general.get(e.book_id), general_rating):
            return False
        if year_read is not None and _read_on(e).year != year_read:
            return False
        if year_added is not None and _added_year(e) != year_added:
            return False
        if author and e.book.author != author:
            return False
        return not q or q in fold(e.book.title) or q in fold(e.book.author or "")

    shown = [e for e in ordered if keep(e)]
    if sort == "leida":
        shown.sort(key=_read_on, reverse=True)
    elif sort == "leida_asc":
        shown.sort(key=_read_on)
    elif sort == "agregada_asc":
        shown.reverse()
    elif sort == "mi_puntaje":
        shown.sort(key=lambda e: -(e.half_stars or 0))
    elif sort == "general":
        shown.sort(key=lambda e: -(general.get(e.book_id) or 0))
    elif sort == "titulo":
        shown.sort(key=lambda e: fold(e.book.title))
    elif sort == "autor":
        shown.sort(key=lambda e: (not e.book.author, fold(e.book.author or ""), fold(e.book.title)))

    return ShelfView(
        entries=shown,
        total=len(entries),
        controls=True,
        sort=sort,
        sorts=sorts,
        my_ratings=MY_RATINGS if is_read else (),
        my_rating=my_rating,
        general_ratings=GENERAL_RATINGS,
        general_rating=general_rating,
        year_read=year_read,
        years_read=years_read,
        year_added=year_added,
        years_added=years_added,
        author=author,
        authors=authors,
        q=params.get("q", "")[:100].strip(),
        favorites_only=favorites_only,
        filtered=bool(
            my_rating or general_rating or year_read or year_added or author or q or favorites_only
        ),
        active_filters=sum(
            bool(f)
            for f in (my_rating, general_rating, year_read, year_added, author, q, favorites_only)
        ),
        sort_label=dict(sorts)[sort],
    )
