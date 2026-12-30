from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from bookd.auth import require_user
from bookd.catalog import Catalog, CatalogUnavailable, get_catalog
from bookd.db import get_db
from bookd.models import User
from bookd.social import search_people
from bookd.templating import templates

router = APIRouter()


@router.get("/buscar")
def search(
    request: Request,
    q: str = "",
    user: User = Depends(require_user),
    catalog: Catalog = Depends(get_catalog),
    db: Session = Depends(get_db),
):
    books, catalog_down = [], False
    if q.strip():
        try:
            books = catalog.search(q)
        except CatalogUnavailable:
            catalog_down = True
    context = {
        "active": "search",
        "q": q,
        "books": books,
        "catalog_down": catalog_down,
        "people": search_people(db, q),
    }
    return templates.TemplateResponse(request, "search.html", context)
