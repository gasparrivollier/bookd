import pytest
from sqlalchemy import func, select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.clubs import (
    club_review,
    create_club,
    current_book,
    is_admin,
    join_club,
    past_books,
    review_progress,
    set_current_book,
)
from bookd.models import ClubMember, ShelfEntry, User

RAYUELA = BookHit("OL1W", "Rayuela", "Julio Cortázar", None, 1963)
PARAMO = BookHit("OL2W", "Pedro Páramo", "Juan Rulfo", None, 1955)


def person(db, n: int) -> User:
    return upsert_google_user(db, f"s{n}", f"u{n}@example.com", f"Persona {n}")


@pytest.fixture
def admin(db):
    return person(db, 1)


@pytest.fixture
def club(db, admin):
    return create_club(db, admin, "Club de los jueves")


def members(db, club):
    return db.scalar(
        select(func.count()).select_from(ClubMember).where(ClubMember.club_id == club.id)
    )


def test_create_club_makes_admin_a_member(db, admin, club):
    assert is_admin(db, admin, club) and members(db, club) == 1 and len(club.invite_token) >= 16


def test_joining_member_is_not_admin(db, club):
    leo = person(db, 2)
    join_club(db, leo, club.invite_token)
    assert not is_admin(db, leo, club)


@pytest.mark.parametrize("name", ["", "   ", "x" * 121])
def test_create_club_rejects_bad_names(db, admin, name):
    with pytest.raises(ValueError):
        create_club(db, admin, name)


def test_join_twice_keeps_one_membership(db, club):
    leo = person(db, 2)
    assert join_club(db, leo, club.invite_token).id == club.id
    join_club(db, leo, club.invite_token)
    assert members(db, club) == 2


def test_join_unknown_token_raises(db):
    with pytest.raises(LookupError):
        join_club(db, person(db, 2), "nope")


def test_non_admin_set_book_raises_permission(db, club):
    leo = person(db, 2)
    join_club(db, leo, club.invite_token)
    with pytest.raises(PermissionError):
        set_current_book(db, leo, club, save_book(db, RAYUELA))
    assert current_book(db, club) is None


def test_set_book_closes_previous_and_keeps_history(db, admin, club):
    set_current_book(db, admin, club, save_book(db, RAYUELA))
    set_current_book(db, admin, club, save_book(db, PARAMO))
    assert current_book(db, club).book.title == "Pedro Páramo"
    assert [p.book.title for p in past_books(db, club)] == ["Rayuela"]
    assert past_books(db, club)[0].finished_at is not None


def test_set_same_book_again_is_noop(db, admin, club):
    book = save_book(db, RAYUELA)
    first = set_current_book(db, admin, club, book)
    assert set_current_book(db, admin, club, book).id == first.id
    assert past_books(db, club) == []


def test_club_review_requires_membership(db, admin, club):
    set_current_book(db, admin, club, save_book(db, RAYUELA))
    with pytest.raises(PermissionError):
        club_review(db, person(db, 2), club, 8, "Bueno")


def test_club_review_requires_current_book(db, admin, club):
    with pytest.raises(ValueError):
        club_review(db, admin, club, 8, "Bueno")


def test_club_review_also_appears_in_diary(db, admin, club):
    book = save_book(db, RAYUELA)
    set_current_book(db, admin, club, book)
    entry = club_review(db, admin, club, 9, "Genial")
    stored = db.scalar(select(ShelfEntry).where(ShelfEntry.user_id == admin.id))
    assert stored.id == entry.id
    assert (stored.state, stored.club_id, stored.half_stars) == ("read", club.id, 9)


def test_progress_counts_members_with_review(db, admin, club):
    leo = person(db, 2)
    join_club(db, leo, club.invite_token)
    set_current_book(db, admin, club, save_book(db, RAYUELA))
    assert review_progress(db, club) == (0, 2)
    club_review(db, admin, club, 9, "Genial")
    assert review_progress(db, club) == (1, 2)


def test_progress_without_book_is_zero_of_members(db, club):
    assert review_progress(db, club) == (0, 1)


def test_change_book_with_existing_reviews_keeps_them(db, admin, club):
    set_current_book(db, admin, club, save_book(db, RAYUELA))
    club_review(db, admin, club, 9, "Genial")
    set_current_book(db, admin, club, save_book(db, PARAMO))
    assert review_progress(db, club) == (0, 1)
    assert db.scalar(select(ShelfEntry.review).where(ShelfEntry.user_id == admin.id)) == "Genial"
