from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.club_reviews import (
    mirror_personal_review,
    review_progress,
    reviews_of,
    save_club_review,
)
from bookd.clubs import add_history_book, create_club, designate_book, join_club, leave_club
from bookd.models import ClubReview, PastRead, ShelfEntry, User
from bookd.shelf import set_review, set_state

LIBRO_A = BookHit("OL91W", "El faro de las nieblas", "Autora Inventada", None, 1990)
LIBRO_B = BookHit("OL92W", "Un río sin nombre", "Autor Inventado", None, 2001)
LIBRO_C = BookHit("OL93W", "Cartas a nadie", "Otra Autora", None, 2010)


def person(db, n: int) -> User:
    return upsert_google_user(db, f"cr{n}", f"cr{n}@example.com", f"Lectora {n}")


@pytest.fixture
def admin(db):
    return person(db, 1)


@pytest.fixture
def club(db, admin):
    return create_club(db, admin, "Club inventado")


@pytest.fixture
def libro(db):
    return save_book(db, LIBRO_A)


def club_review_of(db, user, club_book) -> ClubReview | None:
    db.expire_all()
    return db.scalar(
        select(ClubReview).where(
            ClubReview.user_id == user.id, ClubReview.club_book_id == club_book.id
        )
    )


def entry_of(db, user, book) -> ShelfEntry | None:
    db.expire_all()
    return db.scalar(
        select(ShelfEntry).where(ShelfEntry.user_id == user.id, ShelfEntry.book_id == book.id)
    )


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


# --- open window --------------------------------------------------------------------------


def test_saving_in_the_open_window_creates_personal_and_club_review(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    review = save_club_review(db, admin, club, cb, 9, "Muy bueno", favorite=True)
    entry = entry_of(db, admin, libro)
    assert (entry.state, entry.half_stars, entry.review, entry.favorite) == (
        "read",
        9,
        "Muy bueno",
        True,
    )
    assert entry.club_id is None  # shelf_entries.club_id is no longer written
    stored = club_review_of(db, admin, cb)
    assert stored.id == review.id
    assert (stored.half_stars, stored.review, stored.favorite, stored.late) == (
        9,
        "Muy bueno",
        True,
        False,
    )
    assert stored.entered_by_id == admin.id and stored.read_at == entry.read_at


def test_editing_again_updates_the_same_row(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    first = save_club_review(db, admin, club, cb, 6, "Primera impresión")
    second = save_club_review(
        db, admin, club, cb, 8, "Lo pensé mejor", finished_on=date(2025, 3, 4)
    )
    assert first.id == second.id and count(db, ClubReview) == 1
    stored = club_review_of(db, admin, cb)
    assert (stored.half_stars, stored.review) == (8, "Lo pensé mejor")
    assert stored.read_at.date() == date(2025, 3, 4)
    assert entry_of(db, admin, libro).half_stars == 8


def test_saving_in_one_club_mirrors_to_another_club_with_the_same_open_book(db, admin, libro):
    one = create_club(db, admin, "Club uno")
    two = create_club(db, admin, "Club dos")
    cb_one = designate_book(db, admin, one, libro)
    cb_two = designate_book(db, admin, two, libro)
    save_club_review(db, admin, one, cb_one, 7, "Lindo")
    assert club_review_of(db, admin, cb_two).half_stars == 7


def test_clearing_in_the_open_window_removes_the_club_copy(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    save_club_review(db, admin, club, cb, 7, "Algo")
    save_club_review(db, admin, club, cb, None, "")
    assert club_review_of(db, admin, cb) is None
    assert entry_of(db, admin, libro).state == "read"


def test_rereading_in_the_open_window_counts_for_it(db, admin, club, libro):
    set_state(db, admin, libro, "read")
    set_review(db, admin, libro, 4, "Hace años")
    cb = designate_book(db, admin, club, libro)
    save_club_review(db, admin, club, cb, 9, "Ahora sí", reread=True)
    assert club_review_of(db, admin, cb).half_stars == 9
    entry = entry_of(db, admin, libro)
    assert [p.half_stars for p in entry.past_reads] == [4]


# --- validation ---------------------------------------------------------------------------


def test_non_member_cannot_save(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    with pytest.raises(ValueError):
        save_club_review(db, person(db, 2), club, cb, 8, "Bueno")
    assert count(db, ClubReview) == 0


def test_club_book_of_another_club_is_rejected(db, admin, club, libro):
    other = create_club(db, admin, "Otro club")
    cb_other = designate_book(db, admin, other, libro)
    designate_book(db, admin, club, libro)
    with pytest.raises(ValueError):
        save_club_review(db, admin, club, cb_other, 8, "Bueno")


@pytest.mark.parametrize(
    "half_stars,text,finished_on",
    [
        (0, "x", None),
        (11, "x", None),
        (8, "x" * 5001, None),
        (8, "x", datetime.now(UTC).date() + timedelta(days=2)),
    ],
)
def test_invalid_values_are_rejected_open_and_late(
    db, admin, club, libro, half_stars, text, finished_on
):
    cb = designate_book(db, admin, club, libro)
    with pytest.raises(ValueError):
        save_club_review(db, admin, club, cb, half_stars, text, finished_on=finished_on)
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    with pytest.raises(ValueError):
        save_club_review(db, admin, club, cb, half_stars, text, finished_on=finished_on)
    assert count(db, ClubReview) == 0


# --- late reviews -------------------------------------------------------------------------


def test_late_review_creates_only_a_club_review(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    review = save_club_review(db, admin, club, cb, 7, "Tarde pero seguro")
    assert entry_of(db, admin, libro) is None
    assert count(db, ShelfEntry) == 0 and count(db, PastRead) == 0
    stored = club_review_of(db, admin, cb)
    assert stored.id == review.id and stored.late and stored.entered_by_id == admin.id
    assert stored.read_at == cb.finished_at


def test_late_review_uses_the_given_finish_date(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    save_club_review(db, admin, club, cb, 7, "", finished_on=date(2024, 6, 1))
    assert club_review_of(db, admin, cb).read_at == datetime(2024, 6, 1, 12, tzinfo=UTC)


def test_late_review_leaves_an_existing_personal_review_untouched(db, admin, club, libro):
    set_state(db, admin, libro, "read")
    set_review(db, admin, libro, 3, "Mi lectura de antes", favorite=False)
    cb = designate_book(db, admin, club, libro)
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    db.flush()
    before = entry_of(db, admin, libro)
    snapshot = (
        before.id,
        before.state,
        before.half_stars,
        before.review,
        before.favorite,
        before.read_at,
        before.updated_at,
        before.club_id,
        len(before.past_reads),
    )
    save_club_review(
        db,
        admin,
        club,
        cb,
        10,
        "Distinta",
        favorite=True,
        finished_on=date(2024, 1, 2),
        reread=True,
    )
    db.flush()
    after = entry_of(db, admin, libro)
    assert snapshot == (
        after.id,
        after.state,
        after.half_stars,
        after.review,
        after.favorite,
        after.read_at,
        after.updated_at,
        after.club_id,
        len(after.past_reads),
    )
    assert count(db, ShelfEntry) == 1 and count(db, PastRead) == 0
    assert club_review_of(db, admin, cb).half_stars == 10


def test_late_review_does_not_mark_an_unread_entry_read(db, admin, club, libro):
    set_state(db, admin, libro, "want")
    cb = designate_book(db, admin, club, libro)
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    save_club_review(db, admin, club, cb, 8, "Bueno")
    assert entry_of(db, admin, libro).state == "want"


def test_second_late_review_is_forbidden(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    save_club_review(db, admin, club, cb, 7, "Una vez")
    with pytest.raises(PermissionError):
        save_club_review(db, admin, club, cb, 9, "Otra vez")
    assert club_review_of(db, admin, cb).half_stars == 7


def test_review_from_the_window_cannot_be_changed_after_it_closes(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    save_club_review(db, admin, club, cb, 7, "En término")
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    with pytest.raises(PermissionError):
        save_club_review(db, admin, club, cb, 2, "Cambio de opinión")
    assert club_review_of(db, admin, cb).half_stars == 7


def test_empty_late_review_is_rejected(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    with pytest.raises(ValueError):
        save_club_review(db, admin, club, cb, None, "  ")
    assert count(db, ClubReview) == 0


def test_score_entered_by_an_admin_can_be_replaced_once_by_the_person(db, admin, club, libro):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    cb = add_history_book(db, admin, club, libro, None, 5, 2023, {other.id: 4})
    save_club_review(db, other, club, cb, 8, "En realidad me gustó")
    stored = club_review_of(db, other, cb)
    assert (stored.half_stars, stored.review, stored.entered_by_id, stored.late) == (
        8,
        "En realidad me gustó",
        other.id,
        True,
    )
    assert count(db, ClubReview) == 1 and entry_of(db, other, libro) is None
    with pytest.raises(PermissionError):
        save_club_review(db, other, club, cb, 2, "Otra vez")


def test_score_with_no_author_recorded_can_be_replaced_once(db, admin, club, libro):
    # The one-off history loader leaves entered_by empty: it counts as entered for them.
    cb = add_history_book(db, admin, club, libro, None, 5, 2023, {})
    db.add(ClubReview(club_book_id=cb.id, user_id=admin.id, half_stars=5, late=True))
    db.flush()
    save_club_review(db, admin, club, cb, 9, "Mi puntaje real")
    stored = club_review_of(db, admin, cb)
    assert (stored.half_stars, stored.entered_by_id) == (9, admin.id)
    assert count(db, ClubReview) == 1
    with pytest.raises(PermissionError):
        save_club_review(db, admin, club, cb, 2, "Otra vez")


def test_review_saved_by_the_person_is_never_replaceable_late(db, admin, club, libro):
    # Like reviews carried over by migration 0008 (entered_by == the person).
    cb = add_history_book(db, admin, club, libro, None, 5, 2023, {})
    db.add(ClubReview(club_book_id=cb.id, user_id=admin.id, half_stars=5, entered_by_id=admin.id))
    db.flush()
    with pytest.raises(PermissionError):
        save_club_review(db, admin, club, cb, 9, "No")


def test_history_book_without_a_score_takes_a_late_review(db, admin, club, libro):
    cb = add_history_book(db, admin, club, libro, None, 5, 2023, {})
    save_club_review(db, admin, club, cb, 6, "")
    stored = club_review_of(db, admin, cb)
    assert stored.late and stored.read_at == cb.started_at


# --- mirroring from the personal review ---------------------------------------------------


def two_clubs_with(db, admin, libro):
    one = create_club(db, admin, "Club uno")
    two = create_club(db, admin, "Club dos")
    return one, two, designate_book(db, admin, one, libro), designate_book(db, admin, two, libro)


def test_mirror_touches_every_club_with_the_book_open(db, admin, libro):
    one, two, cb_one, cb_two = two_clubs_with(db, admin, libro)
    set_state(db, admin, libro, "read")
    set_review(db, admin, libro, 8, "Desde el libro", favorite=True)
    assert mirror_personal_review(db, admin, libro) == 2
    for cb in (cb_one, cb_two):
        stored = club_review_of(db, admin, cb)
        assert (stored.half_stars, stored.review, stored.favorite, stored.late) == (
            8,
            "Desde el libro",
            True,
            False,
        )


def test_mirror_skips_clubs_without_the_book_open(db, admin, club, libro):
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    set_state(db, admin, libro, "read")
    set_review(db, admin, libro, 8, "Nada que ver")
    assert mirror_personal_review(db, admin, libro) == 0
    assert count(db, ClubReview) == 0


def test_mirror_skips_clubs_the_person_is_not_in(db, admin, club, libro):
    designate_book(db, admin, club, libro)
    outsider = person(db, 3)
    set_state(db, outsider, libro, "read")
    set_review(db, outsider, libro, 8, "No soy del club")
    assert mirror_personal_review(db, outsider, libro) == 0
    assert count(db, ClubReview) == 0


def test_closing_one_club_freezes_its_copy_while_the_other_still_mirrors(db, admin, libro):
    one, two, cb_one, cb_two = two_clubs_with(db, admin, libro)
    save_club_review(db, admin, one, cb_one, 6, "Primera")
    designate_book(db, admin, one, save_book(db, LIBRO_C))  # closes club one's window
    set_review(db, admin, libro, 9, "Segunda")
    assert mirror_personal_review(db, admin, libro) == 1
    assert club_review_of(db, admin, cb_one).review == "Primera"
    assert club_review_of(db, admin, cb_two).review == "Segunda"


def test_rereading_with_the_window_closed_does_not_touch_closed_clubs(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    save_club_review(db, admin, club, cb, 6, "Primera lectura")
    designate_book(db, admin, club, save_book(db, LIBRO_B))
    set_review(db, admin, libro, 10, "Relectura", reread=True)
    assert mirror_personal_review(db, admin, libro) == 0
    stored = club_review_of(db, admin, cb)
    assert (stored.half_stars, stored.review) == (6, "Primera lectura")


def test_mirror_does_not_touch_history_books(db, admin, club, libro):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    cb = add_history_book(db, admin, club, libro, None, 5, 2023, {other.id: 4})
    set_state(db, other, libro, "read")
    set_review(db, other, libro, 10, "Personal")
    assert mirror_personal_review(db, other, libro) == 0
    assert club_review_of(db, other, cb).half_stars == 4


def test_clearing_the_personal_review_removes_the_open_copies(db, admin, libro):
    one, two, cb_one, cb_two = two_clubs_with(db, admin, libro)
    save_club_review(db, admin, one, cb_one, 6, "Algo")
    set_review(db, admin, libro, None, "")
    assert mirror_personal_review(db, admin, libro) == 2
    assert club_review_of(db, admin, cb_one) is None and club_review_of(db, admin, cb_two) is None


# --- listing and progress -----------------------------------------------------------------


def test_reviews_of_lists_newest_first_and_keeps_former_members(db, admin, club, libro):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    cb = designate_book(db, admin, club, libro)
    save_club_review(db, other, club, cb, 8, "Me voy pronto")
    save_club_review(db, admin, club, cb, 6, "")
    mine = club_review_of(db, admin, cb)
    mine.updated_at = datetime.now(UTC) + timedelta(minutes=1)
    db.flush()
    leave_club(db, other, club)
    assert [r.user_id for r in reviews_of(db, cb)] == [admin.id, other.id]


def test_reviews_of_ignores_empty_rows(db, admin, club, libro):
    cb = designate_book(db, admin, club, libro)
    db.add(ClubReview(club_book_id=cb.id, user_id=admin.id, favorite=True))
    db.flush()
    assert reviews_of(db, cb) == [] and review_progress(db, cb) == (0, 1)


def test_progress_counts_reviews_over_current_members(db, admin, club, libro):
    others = [person(db, n) for n in (2, 3)]
    for other in others:
        join_club(db, other, club.invite_token)
    cb = designate_book(db, admin, club, libro)
    assert review_progress(db, cb) == (0, 3)
    save_club_review(db, others[0], club, cb, 8, "")
    save_club_review(db, admin, club, cb, None, "Sin puntaje")
    assert review_progress(db, cb) == (2, 3)
    leave_club(db, others[0], club)
    assert review_progress(db, cb) == (1, 2)  # a former member's review is not "N de M"


# --- the book page ------------------------------------------------------------------------


def sign_in(client, db, n: int) -> User:
    email = f"crweb{n}@example.com"
    client.get("/test/login", params={"email": email, "name": f"Lector {n}"})
    return db.scalar(select(User).where(User.email == email))


def test_saving_from_the_book_page_mirrors_to_open_clubs(client, db, catalog):
    reader = sign_in(client, db, 1)
    catalog.books = [LIBRO_A, LIBRO_B]
    libro = save_book(db, LIBRO_A)
    one, two, cb_one, cb_two = two_clubs_with(db, reader, libro)
    client.post("/libro/OL91W/estado", data={"estado": "read"})
    response = client.post(
        "/libro/OL91W/resena",
        data={"half_stars": "7", "texto": "Desde la página", "favorito": "1"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    for cb in (cb_one, cb_two):
        stored = club_review_of(db, reader, cb)
        assert (stored.half_stars, stored.review, stored.favorite) == (7, "Desde la página", True)

    designate_book(db, reader, one, save_book(db, LIBRO_B))  # closes club one
    client.post("/libro/OL91W/resena", data={"half_stars": "3", "texto": "Cambié"})
    assert club_review_of(db, reader, cb_one).half_stars == 7
    assert club_review_of(db, reader, cb_two).half_stars == 3
    assert count(db, ClubReview) == 2

    client.post("/libro/OL91W/resena", data={"half_stars": "", "texto": ""})
    assert club_review_of(db, reader, cb_two) is None
    assert club_review_of(db, reader, cb_one).half_stars == 7


def test_reread_from_the_book_page_counts_for_the_open_window(client, db, catalog):
    reader = sign_in(client, db, 2)
    catalog.books = [LIBRO_A]
    client.post("/libro/OL91W/estado", data={"estado": "read"})
    client.post("/libro/OL91W/resena", data={"half_stars": "4", "texto": "Antes"})
    libro = save_book(db, LIBRO_A)
    club = create_club(db, reader, "Club web")
    cb = designate_book(db, reader, club, libro)
    client.post("/libro/OL91W/resena", data={"half_stars": "9", "texto": "Ahora", "relectura": "1"})
    assert club_review_of(db, reader, cb).half_stars == 9
