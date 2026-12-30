from functools import lru_cache

from pydantic import model_validator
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
    google_books_api_key: str = ""
    google_books_base_url: str = "https://www.googleapis.com/books/v1"

    @model_validator(mode="after")
    def _production_guard(self) -> "Settings":
        """Refuse to start in production with development defaults."""
        if self.app_env != "production":
            return self
        if self.session_secret == DEV_SESSION_SECRET or len(self.session_secret) < 32:
            raise ValueError("SESSION_SECRET must be set to a random value of 32+ characters")
        if not self.google_client_id or not self.google_client_secret:
            raise ValueError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set")
        if not self.base_url.startswith("https://") or "localhost" in self.base_url:
            raise ValueError("BASE_URL must be the public https URL of the site")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
