from fastapi import APIRouter, Depends, Request

from bookd.auth import require_user
from bookd.models import User
from bookd.templating import templates

router = APIRouter()


@router.get("/")
def home(request: Request, user: User = Depends(require_user)):
    return templates.TemplateResponse(request, "home.html", {"active": "home", "user": user})
