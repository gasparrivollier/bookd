"""Migration 0008: club admins move to memberships and club reviews get their own table."""

from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from alembic import command
from bookd.config import get_settings
from bookd.models import Base

ALEMBIC_DIR = Path(__file__).resolve().parent.parent / "alembic"


def _drop_create(server: str, name: str, create: bool) -> None:
    admin = create_engine(server + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'drop database if exists "{name}" with (force)'))
        if create:
            conn.execute(text(f'create database "{name}"'))
    admin.dispose()


@pytest.fixture
def scratch(monkeypatch):
    """A throwaway database that alembic (through get_settings) points at."""
    server, test_db = get_settings().database_url.rsplit("/", 1)
    # Named after this session's test database, so parallel sessions do not collide.
    name = f"{test_db}_migration"
    url = f"{server}/{name}"
    _drop_create(server, name, create=True)
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    assert get_settings().database_url.endswith(f"/{name}")
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    engine = create_engine(url)
    try:
        yield cfg, engine
    finally:
        engine.dispose()
        monkeypatch.undo()
        get_settings.cache_clear()
        _drop_create(server, name, create=False)


def _seed(conn) -> dict[str, int]:
    def one(sql: str, **params) -> int:
        return conn.execute(text(sql + " returning id"), params).scalar_one()

    def user(n: int) -> int:
        return one(
            "insert into users (email, google_sub, display_name, handle) values (:e, :s, :d, :h)",
            e=f"m{n}@example.com",
            s=f"sub{n}",
            d=f"Miembro {n}",
            h=f"miembro{n}",
        )

    def book(n: int) -> int:
        return one(
            "insert into books (open_library_id, title) values (:o, :t)",
            o=f"OL{n}W",
            t=f"Libro inventado {n}",
        )

    ids = {"admin": user(1), "ana": user(2), "beto": user(3), "gone": user(4)}
    ids["club"] = one(
        "insert into clubs (name, admin_id, invite_token) values ('Club de prueba', :a, 'tok1')",
        a=ids["admin"],
    )
    for who, joined in (("admin", "2026-01-01"), ("ana", "2026-01-02"), ("beto", "2026-01-03")):
        conn.execute(
            text("insert into club_members (club_id, user_id, joined_at) values (:c, :u, :j)"),
            {"c": ids["club"], "u": ids[who], "j": joined},
        )
    ids["b_closed"], ids["b_open"], ids["b_twice"] = book(1), book(2), book(3)

    def club_book(book_id: int, started: str, finished: str | None) -> int:
        return one(
            "insert into club_books (club_id, book_id, chosen_by_id, started_at, finished_at)"
            " values (:c, :b, :a, :s, :f)",
            c=ids["club"],
            b=book_id,
            a=ids["admin"],
            s=started,
            f=finished,
        )

    # The club read b_twice, then b_closed, then b_twice again (still open is b_open).
    ids["cb_twice_old"] = club_book(ids["b_twice"], "2026-02-01", "2026-03-01")
    ids["cb_closed"] = club_book(ids["b_closed"], "2026-03-01", "2026-04-01")
    ids["cb_twice_new"] = club_book(ids["b_twice"], "2026-04-01", "2026-05-01")
    ids["cb_open"] = club_book(ids["b_open"], "2026-05-01", None)

    def entry(who: str, book_id: int, stars, review, updated: str, club=True, fav=False) -> None:
        conn.execute(
            text(
                "insert into shelf_entries (user_id, book_id, state, half_stars, review, club_id,"
                " favorite, added_at, read_at, updated_at)"
                " values (:u, :b, 'read', :h, :r, :c, :f, :a, :ra, :up)"
            ),
            {
                "u": ids[who],
                "b": book_id,
                "h": stars,
                "r": review,
                "c": ids["club"] if club else None,
                "f": fav,
                "a": "2026-01-15",
                "ra": updated,
                "up": updated,
            },
        )

    entry("admin", ids["b_open"], 8, "Me gustó", "2026-05-10", fav=True)
    entry("ana", ids["b_closed"], 5, None, "2026-03-15")
    entry("beto", ids["b_open"], None, "Sin puntaje", "2026-05-11")
    entry("gone", ids["b_closed"], 3, "Me fui del club", "2026-03-20")
    entry("ana", ids["b_twice"], 9, None, "2026-02-15")  # first window of b_twice
    entry("beto", ids["b_twice"], 7, None, "2026-04-15")  # second window of b_twice
    entry("admin", ids["b_twice"], 4, None, "2026-01-20")  # before any window: latest one
    entry("admin", ids["b_closed"], None, None, "2026-03-16")  # no rating nor text: skipped
    entry("ana", ids["b_open"], 6, "Personal", "2026-05-12", club=False)  # not for the club
    return ids


def _reviews(conn) -> dict[int, tuple]:
    rows = conn.execute(
        text(
            "select user_id, club_book_id, half_stars, review, favorite, read_at, late,"
            " entered_by_id from club_reviews"
        )
    ).fetchall()
    return {(r.user_id, r.club_book_id): r for r in rows}


def test_0008_moves_admins_and_club_reviews(scratch):
    cfg, engine = scratch
    assert ScriptDirectory.from_config(cfg).get_revision("0008") is not None
    command.upgrade(cfg, "0007")
    with engine.begin() as conn:
        ids = _seed(conn)

    command.upgrade(cfg, "0008")
    with engine.connect() as conn:
        admins = conn.execute(
            text("select user_id from club_members where is_admin and club_id = :c"),
            {"c": ids["club"]},
        ).fetchall()
        assert [r.user_id for r in admins] == [ids["admin"]]
        assert "admin_id" not in {c["name"] for c in inspect(conn).get_columns("clubs")}

        reviews = _reviews(conn)
        assert set(reviews) == {
            (ids["admin"], ids["cb_open"]),
            (ids["ana"], ids["cb_closed"]),
            (ids["beto"], ids["cb_open"]),
            (ids["gone"], ids["cb_closed"]),
            (ids["ana"], ids["cb_twice_old"]),
            (ids["beto"], ids["cb_twice_new"]),
            (ids["admin"], ids["cb_twice_new"]),
        }
        mine = reviews[(ids["admin"], ids["cb_open"])]
        assert (mine.half_stars, mine.review, mine.favorite, mine.late) == (
            8,
            "Me gustó",
            True,
            False,
        )
        assert mine.read_at.isoformat().startswith("2026-05-10")
        assert mine.entered_by_id == ids["admin"]
        closed = reviews[(ids["ana"], ids["cb_closed"])]
        assert (closed.half_stars, closed.review, closed.late) == (5, None, False)
        assert reviews[(ids["beto"], ids["cb_open"])].half_stars is None
        assert reviews[(ids["gone"], ids["cb_closed"])].review == "Me fui del club"

        cb = conn.execute(
            text("select is_history, proposed_by_id from club_books where id = :i"),
            {"i": ids["cb_open"]},
        ).one()
        assert (cb.is_history, cb.proposed_by_id) == (False, None)
        # shelf_entries.club_id is kept as it was.
        assert (
            conn.execute(
                text("select count(*) from shelf_entries where club_id is not null")
            ).scalar_one()
            == 8
        )

    command.downgrade(cfg, "0007")
    with engine.connect() as conn:
        assert (
            conn.execute(
                text("select admin_id from clubs where id = :c"), {"c": ids["club"]}
            ).scalar_one()
            == ids["admin"]
        )
        assert "club_reviews" not in inspect(conn).get_table_names()
        assert "is_admin" not in {c["name"] for c in inspect(conn).get_columns("club_members")}

    # Upgrading again over the same data gives the same result.
    command.upgrade(cfg, "0008")
    with engine.connect() as conn:
        assert len(_reviews(conn)) == 7


def test_migrations_match_the_models(scratch):
    cfg, engine = scratch
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_0008_downgrade_handles_rows_only_new_schema_allows(scratch):
    cfg, engine = scratch
    command.upgrade(cfg, "0008")
    with engine.begin() as conn:
        u1, u2 = (
            conn.execute(
                text(
                    "insert into users (email, google_sub, display_name, handle)"
                    " values (:e, :s, 'Alguien', :h) returning id"
                ),
                {"e": f"x{n}@example.com", "s": f"x{n}", "h": f"alguien{n}"},
            ).scalar_one()
            for n in (1, 2)
        )
        club = conn.execute(
            text("insert into clubs (name, invite_token) values ('Dos admins', 't2') returning id")
        ).scalar_one()
        empty = conn.execute(
            text("insert into clubs (name, invite_token) values ('Vacío', 't3') returning id")
        ).scalar_one()
        conn.execute(
            text(
                "insert into club_members (club_id, user_id, is_admin, joined_at)"
                " values (:c, :a, false, '2026-01-01'), (:c, :b, true, '2026-01-02')"
            ),
            {"c": club, "a": u1, "b": u2},
        )
        book = conn.execute(
            text("insert into books (open_library_id, title) values ('OL9W', 'X') returning id")
        ).scalar_one()
        conn.execute(
            text(
                "insert into club_books (club_id, book_id, is_history, started_at, finished_at)"
                " values (:c, :b, true, '2025-06-15 12:00+00', '2025-06-15 12:00+00')"
            ),
            {"c": club, "b": book},
        )

    command.downgrade(cfg, "0007")
    with engine.connect() as conn:
        assert (
            conn.execute(text("select admin_id from clubs where id = :c"), {"c": club}).scalar_one()
            == u2
        )
        assert (
            conn.execute(
                text("select count(*) from clubs where id = :c"), {"c": empty}
            ).scalar_one()
            == 0
        )
        assert (
            conn.execute(
                text("select chosen_by_id from club_books where club_id = :c"), {"c": club}
            ).scalar_one()
            == u2
        )
