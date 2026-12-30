from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from bookd.auth import require_user
from bookd.catalog import BookHit, Catalog, CatalogUnavailable, get_catalog, save_book
from bookd.db import get_db
from bookd.models import Book, Follow, ShelfEntry, User
from bookd.shelf import book_stats, remove_entry, set_favorite, set_review, set_state
from bookd.templating import templates

router = APIRouter()


def _resolve(db: Session, catalog: Catalog, open_library_id: str) -> Book | BookHit:
    """The saved book if we have it, else the catalog's. 404 if neither knows it."""
    book = db.scalar(select(Book).where(Book.open_library_id == open_library_id))
    if book is not None:
        return book
    hit = catalog.get(open_library_id)
    if hit is None:
        raise HTTPException(status_code=404, detail="Libro no encontrado")
    return hit


def _book_for_write(db: Session, catalog: Catalog, open_library_id: str) -> Book:
    try:
        found = _resolve(db, catalog, open_library_id)
    except CatalogUnavailable:
        raise HTTPException(status_code=503, detail="No pudimos cargar este libro ahora") from None
    return save_book(db, found) if isinstance(found, BookHit) else found


def _own_entry(db: Session, user: User, book: Book | BookHit) -> ShelfEntry | None:
    if not isinstance(book, Book):
        return None
    return db.scalar(
        select(ShelfEntry).where(ShelfEntry.user_id == user.id, ShelfEntry.book_id == book.id)
    )


def _followed_reviews(db: Session, user: User, book: Book | BookHit) -> list[ShelfEntry]:
    if not isinstance(book, Book):
        return []
    return list(
        db.scalars(
            select(ShelfEntry)
            .join(Follow, Follow.followee_id == ShelfEntry.user_id)
            .where(
                Follow.follower_id == user.id,
                ShelfEntry.book_id == book.id,
                ShelfEntry.state == "read",
                or_(ShelfEntry.review.is_not(None), ShelfEntry.half_stars.is_not(None)),
            )
            .order_by(ShelfEntry.updated_at.desc())
        )
    )


def _sheet_context(entry: ShelfEntry | None, reread_mode: bool = False) -> dict:
    """What the review sheet needs: the finish date, whether to offer the re-read switch."""
    today = datetime.now(UTC).date()
    read_date = today
    if entry is not None and entry.read_at is not None and not reread_mode:
        read_date = entry.read_at.date()
    has_prior = entry is not None and bool(entry.half_stars or entry.review or entry.past_reads)
    return {
        "today": today.isoformat(),
        "read_date": read_date.isoformat(),
        "reread_mode": reread_mode,
        "has_prior": has_prior,
    }


@router.get("/libro/{open_library_id}")
def book_page(
    request: Request,
    open_library_id: str,
    resenar: str = "",
    relectura: str = "",
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    try:
        book = _resolve(db, catalog, open_library_id)
    except CatalogUnavailable:
        return templates.TemplateResponse(
            request, "book_unavailable.html", {"active": "search"}, status_code=503
        )
    entry = _own_entry(db, user, book)
    sheet_open = resenar == "1" and entry is not None and entry.state == "read"
    context = {
        "active": "search",
        "book": book,
        "entry": entry,
        "sheet_open": sheet_open,
        "reviews": _followed_reviews(db, user, book),
        "stats": book_stats(db, book) if isinstance(book, Book) else None,
        **_sheet_context(entry, reread_mode=sheet_open and relectura == "1"),
    }
    return templates.TemplateResponse(request, "book.html", context)


@router.post("/libro/{open_library_id}/estado")
def change_state(
    request: Request,
    open_library_id: str,
    estado: str = Form(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    book = _book_for_write(db, catalog, open_library_id)
    try:
        if estado == "none":
            remove_entry(db, user, book)
        else:
            set_state(db, user, book, estado)
    except ValueError:
        raise HTTPException(status_code=400, detail="Estado inválido") from None
    db.commit()
    if request.headers.get("HX-Request"):
        entry = _own_entry(db, user, book)
        context = {
            "book": book,
            "entry": entry,
            "sheet_open": estado == "read",
            **_sheet_context(entry),
        }
        return templates.TemplateResponse(request, "_shelf_buttons.html", context)
    suffix = "?resenar=1" if estado == "read" else ""
    return RedirectResponse(f"/libro/{open_library_id}{suffix}", status_code=303)


@router.post("/libro/{open_library_id}/favorito")
def toggle_favorite(
    request: Request,
    open_library_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    book = _book_for_write(db, catalog, open_library_id)
    entry = _own_entry(db, user, book)
    if entry is None:
        raise HTTPException(status_code=400, detail="Primero poné el libro en tu estantería")
    set_favorite(db, user, book, not entry.favorite)
    db.commit()
    if request.headers.get("HX-Request"):
        context = {"book": book, "entry": entry, "sheet_open": False, **_sheet_context(entry)}
        return templates.TemplateResponse(request, "_shelf_buttons.html", context)
    return RedirectResponse(f"/libro/{open_library_id}", status_code=303)


@router.post("/libro/{open_library_id}/resena")
def save_review(
    open_library_id: str,
    half_stars: str = Form(""),
    texto: str = Form(""),
    relectura: str = Form(""),
    fecha: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    book = _book_for_write(db, catalog, open_library_id)
    try:
        stars = int(half_stars) if half_stars.strip() else None
        finished_on = date.fromisoformat(fecha.strip()) if fecha.strip() else None
        set_review(db, user, book, stars, texto, reread=relectura == "1", finished_on=finished_on)
    except ValueError:
        raise HTTPException(status_code=400, detail="Reseña inválida") from None
    db.commit()
    return RedirectResponse(f"/libro/{open_library_id}", status_code=303)
