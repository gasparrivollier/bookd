from fastapi import APIRouter, Depends, Request

from bookd.auth import require_user
from bookd.catalog import Catalog, CatalogUnavailable, get_catalog
from bookd.models import User
from bookd.templating import templates

router = APIRouter()


@router.get("/buscar")
def search(
    request: Request,
    q: str = "",
    user: User = Depends(require_user),
    catalog: Catalog = Depends(get_catalog),
):
    books, catalog_down = [], False
    if q.strip():
        try:
            books = catalog.search(q)
        except CatalogUnavailable:
            catalog_down = True
    context = {"active": "search", "q": q, "books": books, "catalog_down": catalog_down}
    return templates.TemplateResponse(request, "search.html", context)
