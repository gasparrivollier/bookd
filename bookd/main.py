import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from bookd.config import get_settings
from bookd.db import get_engine
from bookd.importer import resume_unfinished
from bookd.routes import auth, books, clubs, imports, pages, profile, search
from bookd.templating import BASE_DIR, templates


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.app_env != "test":  # pick up imports a restart interrupted
            try:
                resume_unfinished(sessionmaker(bind=get_engine(), expire_on_commit=False))
            except Exception:
                logging.getLogger(__name__).exception("could not resume unfinished imports")
        yield

    app = FastAPI(title="Litterato", lifespan=lifespan)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        same_site="lax",
        https_only=settings.app_env == "production",
        max_age=60 * 60 * 24 * 30,
    )

    @app.exception_handler(StarletteHTTPException)
    async def friendly_errors(request: Request, exc: StarletteHTTPException):
        if exc.status_code < 400:  # redirects raised as exceptions (require_user)
            return await http_exception_handler(request, exc)
        generic = {404: "No encontramos esa página.", 405: "Esa acción no está disponible."}
        message = exc.detail if exc.detail not in ("Not Found", "Method Not Allowed") else None
        message = message or generic.get(exc.status_code, "Algo salió mal. Probá de nuevo.")
        signed_in = bool(request.session.get("user_id"))
        return templates.TemplateResponse(
            request,
            "error.html",
            {"message": message, "active": "home" if signed_in else None},
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logging.getLogger(__name__).error("unhandled error", exc_info=exc)
        signed_in = bool(request.scope.get("session", {}).get("user_id"))
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "message": "Algo salió mal. Probá de nuevo.",
                "active": "home" if signed_in else None,
            },
            status_code=500,
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    app.include_router(auth.router)
    app.include_router(pages.router)
    app.include_router(search.router)
    app.include_router(books.router)
    app.include_router(profile.router)
    app.include_router(imports.router)
    app.include_router(clubs.router)
    return app
