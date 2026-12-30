from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from bookd.auth import get_oauth, upsert_google_user
from bookd.config import get_settings
from bookd.db import get_db
from bookd.templating import templates

router = APIRouter()


@router.get("/ingresar")
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {})


@router.get("/auth/google")
async def google_start(request: Request):
    settings = get_settings()
    if not settings.google_client_id:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")
    redirect_uri = f"{settings.base_url}/auth/callback"
    return await get_oauth().google.authorize_redirect(request, redirect_uri)


@router.get("/auth/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    token = await get_oauth().google.authorize_access_token(request)
    info = token.get("userinfo") or {}
    user = upsert_google_user(db, info["sub"], info["email"], info.get("name", ""))
    db.commit()
    request.session["user_id"] = user.id
    return RedirectResponse("/", status_code=303)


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
    request.session["user_id"] = user.id
    return RedirectResponse("/", status_code=303)
