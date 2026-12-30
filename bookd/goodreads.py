"""Reading a Goodreads library export (CSV) into plain rows."""

import csv
import html
import io
import re
from dataclasses import dataclass
from datetime import date

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_REVIEW_CHARS = 5000
REQUIRED = ("Title", "Exclusive Shelf")


class ImportFileError(Exception):
    """The uploaded file cannot be imported. The message is shown to the reader, in Spanish."""


@dataclass(frozen=True)
class GoodreadsRow:
    goodreads_id: str
    title: str
    author: str | None
    isbn13: str | None
    isbn10: str | None
    year: int | None
    shelf: str
    half_stars: int | None
    read_on: str | None
    added_on: str | None
    review: str | None


def clean_review(raw: str | None) -> str | None:
    """Goodreads reviews carry HTML: keep the text, turn <br> into line breaks."""
    if not raw:
        return None
    text = re.sub(r"<\s*br\s*/?\s*>", "\n", raw, flags=re.IGNORECASE)
    text = re.sub(r"</p\s*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:MAX_REVIEW_CHARS] or None


def search_title(title: str) -> str:
    """'Dune (Dune, #1)' -> 'Dune'; 'Rayuela: edición crítica' -> 'Rayuela'."""
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", title).split(":")[0].strip()
    return cleaned or title.strip()


def _isbn(cell: str | None) -> str | None:
    digits = re.sub(r"[^0-9Xx]", "", cell or "").upper()
    return digits or None


def _day(cell: str | None) -> str | None:
    match = re.fullmatch(r"\s*(\d{4})[/-](\d{1,2})[/-](\d{1,2})\s*", cell or "")
    if not match:
        return None
    try:
        return date(*map(int, match.groups())).isoformat()
    except ValueError:
        return None


def _int(cell: str | None) -> int | None:
    cell = (cell or "").strip()
    return int(cell) if cell.isdigit() else None


def _half_stars(cell: str | None) -> int | None:
    """Goodreads rates 1-5 and exports decimals such as "4.0" or "3.5"; 0 means unrated."""
    try:
        rating = float((cell or "").strip())
    except ValueError:
        return None
    return round(rating * 2) if 0.5 <= rating <= 5 else None


def parse_export(raw: bytes) -> list[GoodreadsRow]:
    if len(raw) > MAX_BYTES:
        raise ImportFileError("El archivo es demasiado grande (máximo 5 MB).")
    if not raw.strip():
        raise ImportFileError("El archivo está vacío.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportFileError(
            "No pudimos leer el archivo. ¿Es el CSV que exporta Goodreads?"
        ) from None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames or any(name not in reader.fieldnames for name in REQUIRED):
        raise ImportFileError(
            "Este archivo no parece una exportación de Goodreads. "
            "Exportá tu biblioteca desde Mis libros → Importar y exportar."
        )
    rows: list[GoodreadsRow] = []
    for record in reader:
        title = (record.get("Title") or "").strip()
        if not title:
            continue
        if len(rows) >= MAX_ROWS:
            raise ImportFileError(
                "El archivo tiene más de 5000 libros; es demasiado para importar."
            )
        rows.append(
            GoodreadsRow(
                goodreads_id=(record.get("Book Id") or "").strip(),
                title=title,
                author=(record.get("Author") or "").strip() or None,
                isbn13=_isbn(record.get("ISBN13")),
                isbn10=_isbn(record.get("ISBN")),
                year=_int(record.get("Original Publication Year"))
                or _int(record.get("Year Published")),
                shelf=(record.get("Exclusive Shelf") or "").strip().lower(),
                half_stars=_half_stars(record.get("My Rating")),
                read_on=_day(record.get("Date Read")),
                added_on=_day(record.get("Date Added")),
                review=clean_review(record.get("My Review")),
            )
        )
    return rows
