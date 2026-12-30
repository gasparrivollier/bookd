from fastapi import APIRouter, Depends, Request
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
