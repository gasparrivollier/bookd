from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from bookd.auth import require_user
from bookd.db import get_db
from bookd.models import User
from bookd.social import feed
from bookd.templating import templates

router = APIRouter()


@router.get("/")
def home(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    context = {"active": "home", "user": user, "items": feed(db, user)}
    return templates.TemplateResponse(request, "home.html", context)


@router.get("/privacidad")
def privacy(request: Request):
    return templates.TemplateResponse(request, "privacy.html", {})


MANIFEST = {
    "name": "Litterato",
    "short_name": "Litterato",
    "description": "Seguí tus lecturas, puntuá libros y compartí un club de lectura.",
    "lang": "es",
    "id": "/",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#F4F6F3",
    "theme_color": "#2F6B4F",
    "prefer_related_applications": False,
    "icons": [
        {"src": "/static/app/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/static/app/icon-512.png", "sizes": "512x512", "type": "image/png"},
        {
            "src": "/static/app/icon-maskable-192.png",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "maskable",
        },
        {
            "src": "/static/app/icon-maskable-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
    ],
}


@router.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(MANIFEST, media_type="application/manifest+json")
