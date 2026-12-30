from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from bookd.config import get_settings
from bookd.routes import auth, books, clubs, pages, profile, search
from bookd.templating import BASE_DIR


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Bookd")
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        same_site="lax",
        https_only=settings.app_env == "production",
        max_age=60 * 60 * 24 * 30,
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
    app.include_router(clubs.router)
    return app
