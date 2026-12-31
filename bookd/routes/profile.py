from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from bookd.auth import require_user
from bookd.db import get_db
from bookd.diary import diary, group_by_month
from bookd.models import ShelfEntry, User
from bookd.shelf_view import build_view
from bookd.social import (
    follow,
    followers_count,
    followers_list,
    following_count,
    following_list,
    is_following,
    unfollow,
)
from bookd.templating import templates
from bookd.usernames import change_username, resolve

router = APIRouter()

TABS = (
    ("reading", "Leyendo"),
    ("want", "Quiero leer"),
    ("read", "Leídos"),
    ("diario", "Diario"),
)


def _profile_response(request: Request, db: Session, viewer: User, owner: User, estado: str):
    if estado not in {key for key, _ in TABS}:
        estado = "reading"
    entries = (
        []
        if estado == "diario"
        else db.scalars(
            select(ShelfEntry)
            .where(ShelfEntry.user_id == owner.id, ShelfEntry.state == estado)
            .options(selectinload(ShelfEntry.book))
        ).all()
    )
    rated = db.execute(
        select(
            ShelfEntry.book_id, func.avg(ShelfEntry.half_stars), func.count(ShelfEntry.half_stars)
        )
        .where(
            ShelfEntry.book_id.in_([e.book_id for e in entries]),
            ShelfEntry.half_stars.is_not(None),
        )
        .group_by(ShelfEntry.book_id)
    ).all()
    general = {book_id: float(avg) for book_id, avg, _ in rated}
    general_n = {book_id: n for book_id, _, n in rated}
    view = build_view(list(entries), estado, request.query_params, general)
    counts = dict(
        db.execute(
            select(ShelfEntry.state, func.count())
            .where(ShelfEntry.user_id == owner.id)
            .group_by(ShelfEntry.state)
        ).all()
    )
    is_me = viewer.id == owner.id
    pending_count = (
        db.scalar(
            select(func.count()).where(
                ShelfEntry.user_id == owner.id, ShelfEntry.pending_link.is_(True)
            )
        )
        if is_me
        else 0
    )
    context = {
        "pending_count": pending_count,
        "read_count": counts.get("read", 0),
        "reading_count": counts.get("reading", 0),
        "active": "profile" if is_me else "search",
        "owner": owner,
        "is_me": is_me,
        "following": False if is_me else is_following(db, viewer, owner),
        "following_count": following_count(db, owner),
        "followers_count": followers_count(db, owner),
        "tabs": TABS,
        "estado": estado,
        "entries": view.entries,
        "view": view,
        "diary_months": group_by_month(diary(db, owner)) if estado == "diario" else [],
        "general": general,
        "general_n": general_n,
    }
    return templates.TemplateResponse(request, "profile.html", context)


@router.get("/perfil")
def my_profile(
    request: Request,
    estado: str = "reading",
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return _profile_response(request, db, user, user, estado)


def _by_handle(db: Session, handle: str) -> tuple[User, bool]:
    found = resolve(db, handle)
    if found is None:
        raise HTTPException(status_code=404, detail="Persona no encontrada")
    return found


@router.get("/u/{handle}")
def profile(
    request: Request,
    handle: str,
    estado: str = "reading",
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    owner, old_address = _by_handle(db, handle)
    if old_address:
        return RedirectResponse(f"/u/{owner.handle}", status_code=301)
    return _profile_response(request, db, user, owner, estado)


def _follow_list(request: Request, db: Session, viewer: User, handle: str, *, followers: bool):
    owner, old_address = _by_handle(db, handle)
    if old_address:
        suffix = "seguidores" if followers else "siguiendo"
        return RedirectResponse(f"/u/{owner.handle}/{suffix}", status_code=301)
    is_me = viewer.id == owner.id
    if followers:
        people = followers_list(db, owner)
        heading = "Seguidores"
        empty = (
            "Todavía nadie te sigue."
            if is_me
            else f"{owner.first_name} todavía no tiene seguidores."
        )
    else:
        people = following_list(db, owner)
        heading = "Siguiendo"
        empty = (
            "Todavía no seguís a nadie."
            if is_me
            else f"{owner.first_name} todavía no sigue a nadie."
        )
    context = {
        "active": "profile" if is_me else "search",
        "owner": owner,
        "is_me": is_me,
        "people": people,
        "heading": heading,
        "empty": empty,
        "back_to": "/perfil" if is_me else f"/u/{owner.handle}",
    }
    return templates.TemplateResponse(request, "follow_list.html", context)


@router.get("/u/{handle}/siguiendo")
def following_page(
    request: Request,
    handle: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return _follow_list(request, db, user, handle, followers=False)


@router.get("/u/{handle}/seguidores")
def followers_page(
    request: Request,
    handle: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return _follow_list(request, db, user, handle, followers=True)


def _follow_change(request: Request, handle: str, user: User, db: Session, *, add: bool):
    target, _ = _by_handle(db, handle)
    try:
        follow(db, user, target) if add else unfollow(db, user, target)
    except ValueError:
        raise HTTPException(status_code=400, detail="No podés seguirte a vos mismo") from None
    db.commit()
    if request.headers.get("HX-Request"):
        context = {
            "owner": target,
            "following": add,
            "followers_count": followers_count(db, target),
            "oob": True,
        }
        return templates.TemplateResponse(request, "_follow_button.html", context)
    return RedirectResponse(f"/u/{target.handle}", status_code=303)


@router.post("/u/{handle}/seguir")
def follow_user(
    request: Request,
    handle: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return _follow_change(request, handle, user, db, add=True)


@router.post("/u/{handle}/dejar-de-seguir")
def unfollow_user(
    request: Request,
    handle: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return _follow_change(request, handle, user, db, add=False)


@router.get("/perfil/usuario")
def username_form(request: Request, user: User = Depends(require_user)):
    return templates.TemplateResponse(
        request, "username_form.html", {"active": "profile", "value": user.handle}
    )


@router.post("/perfil/usuario")
def username_submit(
    request: Request,
    usuario: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    error = change_username(db, user, usuario)
    if error:
        context = {"active": "profile", "value": usuario.strip().removeprefix("@"), "error": error}
        return templates.TemplateResponse(request, "username_form.html", context, status_code=400)
    db.commit()
    return RedirectResponse("/perfil", status_code=303)
