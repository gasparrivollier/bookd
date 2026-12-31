import re
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from bookd import clock
from bookd.auth import current_user, require_user
from bookd.catalog import (
    BookHit,
    Catalog,
    CatalogUnavailable,
    dedupe,
    find_hit,
    get_catalog,
    save_book,
)
from bookd.club_reviews import (
    EmptyReview,
    review_progress,
    reviews_of,
    save_club_review,
)
from bookd.club_stats import book_average, club_summary, highlights, member_stats, rankings
from bookd.clubs import (
    add_history_book,
    block_member,
    club_books,
    club_members,
    create_club,
    current_book,
    designate_book,
    is_admin,
    is_member,
    join_club,
    leave_club,
    previous_book,
    remove_club_book,
    remove_member,
    set_admin,
    undo_designation,
    user_clubs,
)
from bookd.config import get_settings
from bookd.db import get_db
from bookd.diary import MONTHS
from bookd.models import Club, ClubBook, ClubReview, ShelfEntry, User
from bookd.review_sheet import parse_finish_date, sheet_context
from bookd.templating import templates

router = APIRouter()

VIEWS = ("leyendo", "historial", "miembros", "resumen")


def _member_club(db: Session, user: User, club_id: int) -> Club:
    club = db.get(Club, club_id)
    if club is None or not is_member(db, user, club):
        raise HTTPException(status_code=404, detail="Club no encontrado")
    return club


def _admin_club(db: Session, user: User, club_id: int) -> Club:
    club = _member_club(db, user, club_id)
    if not is_admin(db, user, club):
        raise HTTPException(status_code=403, detail="Solo un admin puede hacer esto")
    return club


def _club_book(db: Session, club: Club, club_book_id: int) -> ClubBook:
    club_book = db.get(ClubBook, club_book_id)
    if club_book is None or club_book.club_id != club.id:
        raise HTTPException(status_code=404, detail="Libro no encontrado")
    return club_book


def _member_by_id(db: Session, club: Club, raw: str) -> User | None:
    """The member with that id, or None when blank. 400 when it is not a member."""
    if not raw.strip():
        return None
    try:
        user = db.get(User, int(raw))
    except ValueError:
        user = None
    if user is None or not is_member(db, user, club):
        raise HTTPException(status_code=400, detail="Esa persona no está en el club")
    return user


def _get_book(db: Session, catalog: Catalog, ol_id: str):
    try:
        hit = find_hit(db, catalog, ol_id)
    except CatalogUnavailable:
        raise HTTPException(status_code=503, detail="No pudimos cargar el libro ahora") from None
    if hit is None:
        raise HTTPException(status_code=404, detail="Libro no encontrado")
    return save_book(db, hit) if isinstance(hit, BookHit) else hit


def _search(catalog: Catalog, q: str):
    if not q.strip():
        return [], False
    try:
        return dedupe(catalog.search(q)), False
    except CatalogUnavailable:
        return [], True


def _when(club_book: ClubBook) -> str:
    """'Marzo 2025' for a book loaded by hand (its day is approximate), else the full day."""
    moment = (club_book.finished_at or club_book.started_at).astimezone(clock.LOCAL)
    if club_book.is_history:
        return f"{MONTHS[moment.month - 1]} {moment.year}"
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"


@router.get("/club")
def club_tab(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    cards = []
    for club in user_clubs(db, user):
        current = current_book(db, club)
        reviewed = total = 0
        mine = None
        if current is not None:
            reviewed, total = review_progress(db, current)
            mine = (
                db.scalar(
                    select(ClubReview.id).where(
                        ClubReview.club_book_id == current.id, ClubReview.user_id == user.id
                    )
                )
                is not None
            )
        cards.append(
            {"club": club, "current": current, "reviewed": reviewed, "total": total, "mine": mine}
        )
    return templates.TemplateResponse(request, "club_list.html", {"active": "club", "cards": cards})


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


@router.post("/club/unirse")
def join_by_link(link: str = Form(""), user: User = Depends(require_user)):
    path = re.split(r"[?#]", link.strip(), maxsplit=1)[0].rstrip("/")
    found = re.search(r"([A-Za-z0-9_-]{16,})$", path)
    if found is None:
        raise HTTPException(status_code=400, detail="Pegá el link de invitación completo")
    return RedirectResponse(f"/club/unirse/{found.group(1)}", status_code=303)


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
    vista: str = "leyendo",
    hoja: str = "",
    libro: int = 0,
    persona: int = 0,
    elegido: str = "",
    q: str = "",
    relectura: str = "",
    aviso: str = "",
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    club = _member_club(db, user, club_id)
    admin = is_admin(db, user, club)
    view = vista if vista in VIEWS else "leyendo"
    members = club_members(db, club)
    current = current_book(db, club)
    context = {
        "active": "club",
        "club": club,
        "me": user,
        "is_admin": admin,
        "view": view,
        "views": VIEWS,
        "members": members,
        "current": current,
        "sheet": "",
        "q": q,
        "results": [],
        "catalog_down": False,
        "invite_url": f"{get_settings().base_url}/club/unirse/{club.invite_token}",
        "close_url": f"/club/{club.id}?vista={view}",
        "today": clock.local_now(),
        "saved_empty": aviso == "sinpuntaje",
    }
    my_reviews = {
        r.club_book_id: r
        for r in db.scalars(
            select(ClubReview)
            .join(ClubBook, ClubBook.id == ClubReview.club_book_id)
            .where(ClubBook.club_id == club.id, ClubReview.user_id == user.id)
        )
    }

    if view == "leyendo":
        reviewed, total = review_progress(db, current) if current else (0, len(members))
        everyone = reviews_of(db, current) if current else []
        context.update(
            reviewed=reviewed,
            total=total,
            my_review=my_reviews.get(current.id) if current else None,
            others=[r for r in everyone if r.user_id != user.id],
            previous=previous_book(db, club) if admin and current else None,
        )
    elif view == "historial":
        rows = []
        for club_book in club_books(db, club):
            average, raters = book_average(db, club_book)
            rows.append(
                {
                    "cb": club_book,
                    "when": _when(club_book),
                    "average": average,
                    "raters": raters,
                    "open": current is not None and current.id == club_book.id,
                    "mine": my_reviews.get(club_book.id),
                }
            )
        context["rows"] = rows
    elif view == "miembros":
        context["stats"] = member_stats(db, club)
    else:
        best, worst = rankings(db, club)
        context.update(
            summary=club_summary(db, club), best=best, worst=worst, top=highlights(db, club)
        )

    if hoja in ("designar", "agregar") and admin:
        context["sheet"] = hoja
        context["results"], context["catalog_down"] = _search(catalog, q)
        context["chosen"], context["pick_error"] = None, ""
        if elegido:
            try:
                context["chosen"] = find_hit(db, catalog, elegido)
                if context["chosen"] is None:
                    context["pick_error"] = "No pudimos cargar ese libro. Probá con otro resultado."
            except CatalogUnavailable:
                context["pick_error"] = (
                    "No pudimos cargar el libro ahora. Probá de nuevo en un rato."
                )
        chosen = context["chosen"]
        on_club = [
            cb
            for cb in club_books(db, club)
            if chosen is not None and cb.book.open_library_id == chosen.open_library_id
        ]
        is_current = current is not None and any(cb.id == current.id for cb in on_club)
        context["chosen_is_current"] = is_current
        context["chosen_read"] = bool(on_club) and not is_current
        previous = previous_book(db, club)
        context["chosen_is_previous"] = previous is not None and any(
            cb.id == previous.id for cb in on_club
        )
        context["months"] = MONTHS
        context["loaded_when"] = _when(on_club[0]) if hoja == "agregar" and on_club else ""
        # What was already filled in survives "Elegir otro libro".
        kept = {
            key: value
            for key, value in request.query_params.items()
            if key in ("mes", "anio", "propuesto_por") or key.startswith("puntaje_")
        }
        context["kept"], context["kept_query"] = kept, urlencode(kept)
        context["this_year"] = context["today"].year
    elif hoja == "miembro" and admin:
        target = db.get(User, persona)
        if target is not None and is_member(db, target, club):
            context["sheet"] = "miembro"
            context["target"] = target
            context["target_is_admin"] = is_admin(db, target, club)
    elif hoja == "resena":
        target_book = _club_book(db, club, libro) if libro else current
        if target_book is not None:
            is_open = current is not None and current.id == target_book.id
            mine = my_reviews.get(target_book.id)
            if is_open:
                entry = db.scalar(
                    select(ShelfEntry).where(
                        ShelfEntry.user_id == user.id, ShelfEntry.book_id == target_book.book_id
                    )
                )
                sheet = sheet_context(entry, reread_mode=relectura == "1" and entry is not None)
                context["marks_read"] = entry is None or entry.state != "read"
            elif mine is not None and mine.entered_by_id == user.id:
                entry = None  # already reviewed on their own: nothing to add
                sheet = None
            else:
                entry = mine  # maybe a score an admin entered for them
                sheet = sheet_context(None)
                moment = target_book.finished_at or target_book.started_at
                sheet["read_date"] = moment.astimezone(clock.LOCAL).date()
            if sheet is not None:
                context.update(sheet)
                context.update(
                    sheet="resena",
                    book=target_book.book,
                    entry=entry,
                    sheet_action=f"/club/{club.id}/libro/{target_book.id}/resena",
                    sheet_close=context["close_url"],
                    sheet_note=None
                    if is_open
                    else (
                        f"Reseña tardía para {club.name}: queda solo en el club y "
                        "no cambia tu reseña personal."
                    ),
                )
                if not is_open:
                    context["has_prior"] = False
    return templates.TemplateResponse(request, "club.html", context)


@router.post("/club/{club_id}/designar")
def designate(
    club_id: int,
    ol_id: str = Form(...),
    propuesto_por: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    club = _admin_club(db, user, club_id)
    proposer = _member_by_id(db, club, propuesto_por)
    designate_book(db, user, club, _get_book(db, catalog, ol_id), proposed_by=proposer)
    db.commit()
    return RedirectResponse(f"/club/{club.id}", status_code=303)


@router.post("/club/{club_id}/deshacer")
def undo(
    club_id: int,
    libro: int = Form(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    club = _admin_club(db, user, club_id)
    try:
        undo_designation(db, user, club, libro)
    except ValueError:
        raise HTTPException(status_code=400, detail="Ese cambio ya no se puede deshacer") from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}", status_code=303)


@router.post("/club/{club_id}/historial")
async def add_history(
    request: Request,
    club_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    club = _admin_club(db, user, club_id)
    form = await request.form()
    proposer = _member_by_id(db, club, str(form.get("propuesto_por", "")))
    scores: dict[int, int | None] = {}
    try:
        month, year = int(form.get("mes", "")), int(form.get("anio", ""))
        for member in club_members(db, club):
            raw = str(form.get(f"puntaje_{member.user_id}", "")).strip()
            scores[member.user_id] = int(raw) if raw else None
        book = _get_book(db, catalog, str(form.get("ol_id", "")))
        add_history_book(db, user, club, book, proposer, month, year, scores)
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Revisá el mes, el año y los puntajes"
        ) from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}?vista=historial", status_code=303)


@router.post("/club/{club_id}/libro/{club_book_id}/borrar")
def delete_book(
    club_id: int,
    club_book_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    club = _admin_club(db, user, club_id)
    remove_club_book(db, user, club, _club_book(db, club, club_book_id))
    db.commit()
    return RedirectResponse(f"/club/{club.id}?vista=historial", status_code=303)


@router.post("/club/{club_id}/libro/{club_book_id}/resena")
def review(
    club_id: int,
    club_book_id: int,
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
    club_book = _club_book(db, club, club_book_id)
    current = current_book(db, club)
    is_open = current is not None and current.id == club_book.id
    try:
        stars = int(half_stars.strip()) if half_stars.strip() else None
        saved = save_club_review(
            db,
            user,
            club,
            club_book,
            stars,
            texto,
            favorite=favorito == "1",
            reread=relectura == "1",
            finished_on=parse_finish_date(dia, mes, anio, fecha),
        )
    except PermissionError:
        raise HTTPException(status_code=403, detail="Ya reseñaste este libro") from None
    except EmptyReview:
        raise HTTPException(status_code=400, detail="Poné un puntaje o escribí algo.") from None
    except ValueError:
        raise HTTPException(status_code=400, detail="Reseña inválida") from None
    db.commit()
    view = "leyendo" if is_open else "historial"
    notice = "&aviso=sinpuntaje" if saved is None else ""
    return RedirectResponse(f"/club/{club.id}?vista={view}{notice}", status_code=303)


@router.post("/club/{club_id}/miembros/{user_id}/admin")
def change_role(
    club_id: int,
    user_id: int,
    valor: str = Form("1"),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    club = _admin_club(db, user, club_id)
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    try:
        set_admin(db, user, club, target, valor == "1")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=_member_error(error)) from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}?vista=miembros", status_code=303)


@router.post("/club/{club_id}/miembros/{user_id}/sacar")
def kick(
    club_id: int,
    user_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    club = _admin_club(db, user, club_id)
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    try:
        remove_member(db, user, club, target)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=_member_error(error)) from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}?vista=miembros", status_code=303)


@router.post("/club/{club_id}/miembros/{user_id}/bloquear")
def block(
    club_id: int,
    user_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    club = _admin_club(db, user, club_id)
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    try:
        block_member(db, user, club, target)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=_member_error(error)) from None
    db.commit()
    return RedirectResponse(f"/club/{club.id}?vista=miembros", status_code=303)


@router.post("/club/{club_id}/salir")
def leave(club_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    club = _member_club(db, user, club_id)
    try:
        leave_club(db, user, club)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=_member_error(error)) from None
    db.commit()
    return RedirectResponse("/club", status_code=303)


def _member_error(error: ValueError) -> str:
    text = str(error)
    if "at least one admin" in text or "last admin" in text or "another admin" in text:
        return "El club necesita al menos un admin: nombrá a otra persona antes."
    return "Esa persona no está en el club"
