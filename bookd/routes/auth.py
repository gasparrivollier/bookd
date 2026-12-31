from authlib.integrations.starlette_client import OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from bookd.auth import get_oauth, upsert_google_user
from bookd.clubs import join_club
from bookd.config import get_settings
from bookd.db import get_db
from bookd.models import User
from bookd.templating import templates

router = APIRouter()


def finish_login(request: Request, db: Session, user: User) -> RedirectResponse:
    """Start the session; if the user came from a club invite link, join that club."""
    request.session["user_id"] = user.id
    token = request.session.pop("pending_join", None)
    if token:
        try:
            club = join_club(db, user, token)
            db.commit()
            return RedirectResponse(f"/club/{club.id}", status_code=303)
        except LookupError:
            pass
    return RedirectResponse("/", status_code=303)


@router.get("/ingresar")
def login_page(request: Request, error: str = ""):
    return templates.TemplateResponse(request, "login.html", {"failed": bool(error)})


@router.get("/auth/google")
async def google_start(request: Request):
    settings = get_settings()
    if not settings.google_client_id:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")
    redirect_uri = f"{settings.base_url}/auth/callback"
    return await get_oauth().google.authorize_redirect(request, redirect_uri)


@router.get("/auth/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    try:
        token = await get_oauth().google.authorize_access_token(request)
    except OAuthError:  # cancelled, expired or replayed sign-in
        return RedirectResponse("/ingresar?error=1", status_code=303)
    info = token.get("userinfo") or {}
    user = upsert_google_user(db, info["sub"], info["email"], info.get("name", ""))
    db.commit()
    return finish_login(request, db, user)


@router.post("/salir")
def logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse("/ingresar", status_code=303)


@router.get("/test/login")
def test_login(request: Request, email: str, name: str = "", db: Session = Depends(get_db)):
    """Sign in without Google. Only mounted when APP_ENV=test."""
    if get_settings().app_env != "test":
        raise HTTPException(status_code=404)
    user = upsert_google_user(db, f"test-{email}", email, name)
    db.commit()
    return finish_login(request, db, user)
