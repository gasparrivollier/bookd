import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://bookd:bookd@localhost:5433/bookd_test")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from bookd.catalog import BookHit, CatalogUnavailable, get_catalog
from bookd.config import get_settings
from bookd.db import get_db
from bookd.main import create_app
from bookd.routes.imports import get_launcher


def _ensure_test_database(url: str) -> None:
    admin = create_engine(url.rsplit("/", 1)[0] + "/postgres", isolation_level="AUTOCOMMIT")
    name = url.rsplit("/", 1)[1]
    with admin.connect() as conn:
        exists = conn.execute(text("select 1 from pg_database where datname = :n"), {"n": name})
        if exists.first() is None:
            conn.execute(text(f'create database "{name}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def engine():
    url = get_settings().database_url
    _ensure_test_database(url)
    eng = create_engine(url)
    from bookd.models import Base

    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """A session inside a transaction that is rolled back after each test."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    outer.rollback()
    connection.close()


class FakeCatalog:
    """Stands in for Open Library. Set `books` to what it knows, `down` to simulate an outage."""

    def __init__(self):
        self.books: list[BookHit] = []
        self.isbns: dict[str, BookHit] = {}
        self.down = False
        self.calls = 0

    def by_isbn(self, isbn: str) -> BookHit | None:
        self.calls += 1
        if self.down:
            raise CatalogUnavailable("down")
        return self.isbns.get(isbn)

    def search(self, query: str) -> list[BookHit]:
        self.calls += 1
        if self.down:
            raise CatalogUnavailable("down")
        return [b for b in self.books if query.lower() in b.title.lower()]

    def get(self, open_library_id: str) -> BookHit | None:
        if self.down:
            raise CatalogUnavailable("down")
        return next((b for b in self.books if b.open_library_id == open_library_id), None)


@pytest.fixture
def catalog():
    return FakeCatalog()


@pytest.fixture
def app(db, catalog):
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db
    application.dependency_overrides[get_catalog] = lambda: catalog
    application.dependency_overrides[get_launcher] = lambda: lambda job_id: None
    return application


@pytest.fixture
def client(app):
    return TestClient(app)
