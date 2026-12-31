from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from bookd.auth import current_user, require_user
from bookd.catalog import Catalog, CatalogUnavailable, get_catalog, save_book
from bookd.club_reviews import review_progress, reviews_of, save_club_review
from bookd.clubs import (
    club_members,
    create_club,
    current_book,
    designate_book,
    is_admin,
    is_member,
    join_club,
    past_books,
    user_clubs,
)
from bookd.config import get_settings
from bookd.db import get_db
from bookd.models import Club, ClubReview, ShelfEntry, User
from bookd.review_sheet import parse_finish_date, sheet_context
from bookd.templating import templates

router = APIRouter()


def _member_club(db: Session, user: User, club_id: int) -> Club:
    club = db.get(Club, club_id)
    if club is None or not is_member(db, user, club):
        raise HTTPException(status_code=404, detail="Club no encontrado")
    return club


@router.get("/club")
def club_tab(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    clubs = user_clubs(db, user)
    if len(clubs) == 1:
        return RedirectResponse(f"/club/{clubs[0].id}", status_code=303)
    return templates.TemplateResponse(request, "club_list.html", {"active": "club", "clubs": clubs})


@router.post("/club/nuevo")
def new_club(
    nombre: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)
):
    try:
        club = create_club(db, user, nombre)
    except ValueError:
        raise HTTPException(status_code=400, detail="Poné un nombre de hasta 120 letras") from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}", status_code=303)


@router.get("/club/unirse/{token}")
def join(
    request: Request,
    token: str,
    user: User | None = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        request.session["pending_join"] = token
        return RedirectResponse("/ingresar", status_code=303)
    try:
        club = join_club(db, user, token)
    except LookupError:
        raise HTTPException(status_code=404, detail="Invitación no válida") from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}", status_code=303)


@router.get("/club/{club_id}")
def club_page(
    request: Request,
    club_id: int,
    q: str = "",
    resenar: str = "",
    relectura: str = "",
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    club = _member_club(db, user, club_id)
    admin = is_admin(db, user, club)
    results, catalog_down = [], False
    if admin and q.strip():
        try:
            results = catalog.search(q)
        except CatalogUnavailable:
            catalog_down = True
    current = current_book(db, club)
    my_entry = my_review = None
    if current is not None:
        reviewed, total = review_progress(db, current)
        my_entry = db.scalar(
            select(ShelfEntry).where(
                ShelfEntry.user_id == user.id, ShelfEntry.book_id == current.book_id
            )
        )
        my_review = db.scalar(
            select(ClubReview).where(
                ClubReview.user_id == user.id, ClubReview.club_book_id == current.id
            )
        )
    else:
        reviewed, total = 0, len(club_members(db, club))
    context = {
        "active": "club",
        "club": club,
        "is_admin": admin,
        "current": current,
        "reviewed": reviewed,
        "total": total,
        "my_entry": my_review,
        "entry": my_entry,
        "book": current.book if current else None,
        "sheet_open": resenar == "1" and current is not None,
        **sheet_context(my_entry, reread_mode=relectura == "1" and my_entry is not None),
        "reviews": reviews_of(db, current) if current else [],
        "past": past_books(db, club),
        "q": q,
        "results": results,
        "catalog_down": catalog_down,
        "invite_url": f"{get_settings().base_url}/club/unirse/{club.invite_token}",
    }
    return templates.TemplateResponse(request, "club.html", context)


@router.post("/club/{club_id}/libro")
def choose_book(
    club_id: int,
    ol_id: str = Form(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    club = _member_club(db, user, club_id)
    if not is_admin(db, user, club):
        raise HTTPException(status_code=403, detail="Solo el admin elige el libro")
    try:
        hit = catalog.get(ol_id)
    except CatalogUnavailable:
        raise HTTPException(status_code=503, detail="No pudimos cargar el libro ahora") from None
    if hit is None:
        raise HTTPException(status_code=404, detail="Libro no encontrado")
    designate_book(db, user, club, save_book(db, hit))
    db.commit()
    return RedirectResponse(f"/club/{club.id}", status_code=303)


@router.post("/club/{club_id}/resena")
def review(
    club_id: int,
    half_stars: str = Form(""),
    texto: str = Form(""),
    favorito: str = Form(""),
    relectura: str = Form(""),
    fecha: str = Form(""),
    dia: str = Form(""),
    mes: str = Form(""),
    anio: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    club = _member_club(db, user, club_id)
    current = current_book(db, club)
    try:
        if current is None:
            raise ValueError("the club has no current book")
        stars = int(half_stars.strip()) if half_stars.strip() else None
        save_club_review(
            db,
            user,
            club,
            current,
            stars,
            texto,
            favorite=favorito == "1",
            reread=relectura == "1",
            finished_on=parse_finish_date(dia, mes, anio, fecha),
        )
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Reseña inválida o el club no tiene libro"
        ) from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}", status_code=303)
