from collections.abc import Callable

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from bookd.auth import require_user
from bookd.catalog import Catalog, CatalogUnavailable, get_catalog
from bookd.db import get_db
from bookd.goodreads import MAX_BYTES, ImportFileError, parse_export
from bookd.importer import ACTIVE, create_job, launch
from bookd.inbox import get_pending, keep_entry, link_entry, pending_entries, remove_pending
from bookd.models import ImportJob, User
from bookd.templating import templates

router = APIRouter()


def get_launcher() -> Callable[[int], None]:
    """Starts a job in the background. Tests replace it so no thread is spawned."""
    return launch


def _active_job(db: Session, user: User) -> ImportJob | None:
    return db.scalar(
        select(ImportJob)
        .where(ImportJob.user_id == user.id, ImportJob.status.in_(ACTIVE))
        .order_by(ImportJob.id.desc())
    )


def _form(request: Request, db: Session, user: User, error: str | None = None, status: int = 200):
    context = {"active": "profile", "error": error, "active_job": _active_job(db, user)}
    return templates.TemplateResponse(request, "import_form.html", context, status_code=status)


@router.get("/importar")
def import_form(
    request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)
):
    return _form(request, db, user)


@router.post("/importar")
async def import_upload(
    request: Request,
    archivo: UploadFile = File(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    launcher: Callable[[int], None] = Depends(get_launcher),
):
    raw = await archivo.read(MAX_BYTES + 1)
    try:
        job = create_job(db, user, parse_export(raw))
    except ImportFileError as exc:
        return _form(request, db, user, error=str(exc), status=400)
    db.commit()
    launcher(job.id)
    return RedirectResponse(f"/importar/{job.id}", status_code=303)


@router.get("/importar/pendientes")
def inbox(
    request: Request,
    entry: int | None = None,
    q: str = "",
    aviso: str = "",
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    hits, catalog_down = [], False
    if entry is not None and q.strip():
        try:
            hits = catalog.search(q)
        except CatalogUnavailable:
            catalog_down = True
    context = {
        "active": "profile",
        "items": pending_entries(db, user),
        "search_entry": entry,
        "q": q,
        "hits": hits,
        "catalog_down": catalog_down,
        "aviso": aviso,
    }
    return templates.TemplateResponse(request, "import_inbox.html", context)


def _own_pending(db: Session, user: User, entry_id: int):
    entry = get_pending(db, user, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Ese libro ya no está en la bandeja.")
    return entry


@router.post("/importar/pendientes/{entry_id}/vincular")
def inbox_link(
    entry_id: int,
    ol_id: str = Form(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
    catalog: Catalog = Depends(get_catalog),
):
    entry = _own_pending(db, user, entry_id)
    try:
        hit = catalog.get(ol_id)
    except CatalogUnavailable:
        raise HTTPException(status_code=503, detail="No pudimos buscar libros ahora.") from None
    if hit is None:
        raise HTTPException(status_code=404, detail="Libro no encontrado")
    linked = link_entry(db, user, entry, hit)
    db.commit()
    suffix = "" if linked else "?aviso=duplicado"
    return RedirectResponse(f"/importar/pendientes{suffix}", status_code=303)


@router.post("/importar/pendientes/{entry_id}/mantener")
def inbox_keep(entry_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    keep_entry(db, _own_pending(db, user, entry_id))
    db.commit()
    return RedirectResponse("/importar/pendientes", status_code=303)


@router.post("/importar/pendientes/{entry_id}/quitar")
def inbox_remove(entry_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    remove_pending(db, _own_pending(db, user, entry_id))
    db.commit()
    return RedirectResponse("/importar/pendientes", status_code=303)


@router.get("/importar/{job_id:int}")
def import_status(
    request: Request,
    job_id: int,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    job = db.get(ImportJob, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="No encontramos esa importación.")
    template = (
        "_import_progress.html" if request.headers.get("HX-Request") else "import_status.html"
    )
    return templates.TemplateResponse(request, template, {"active": "profile", "job": job})
