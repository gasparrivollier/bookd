from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="Bookd")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
