from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SESSION_SECRET = "dev-only-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+psycopg://bookd:bookd@localhost:5433/bookd"
    session_secret: str = DEV_SESSION_SECRET
    google_client_id: str = ""
    google_client_secret: str = ""
    base_url: str = "http://localhost:8000"
    open_library_base_url: str = "https://openlibrary.org"


@lru_cache
def get_settings() -> Settings:
    return Settings()
