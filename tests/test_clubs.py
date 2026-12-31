import pytest
from sqlalchemy import func, select

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.club_reviews import review_progress, reviews_of, save_club_review
from bookd.club_stats import member_stats
from bookd.clubs import (
    add_history_book,
    block_member,
    club_books,
    club_members,
    create_club,
    current_book,
    designate_book,
    is_admin,
    is_member,
    join_club,
    leave_club,
    past_books,
    previous_book,
    remove_member,
    set_admin,
    undo_designation,
    user_clubs,
)
from bookd.models import ClubBook, ClubMember, ClubReview, ShelfEntry, User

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
        designate_book(db, leo, club, save_book(db, RAYUELA))
    assert current_book(db, club) is None


def test_set_book_closes_previous_and_keeps_history(db, admin, club):
    designate_book(db, admin, club, save_book(db, RAYUELA))
    designate_book(db, admin, club, save_book(db, PARAMO))
    assert current_book(db, club).book.title == "Pedro Páramo"
    assert [p.book.title for p in past_books(db, club)] == ["Rayuela"]
    assert past_books(db, club)[0].finished_at is not None


def test_set_same_book_again_is_noop(db, admin, club):
    book = save_book(db, RAYUELA)
    first = designate_book(db, admin, club, book)
    assert designate_book(db, admin, club, book).id == first.id
    assert past_books(db, club) == []


def test_club_review_requires_membership(db, admin, club):
    cb = designate_book(db, admin, club, save_book(db, RAYUELA))
    with pytest.raises(ValueError):
        save_club_review(db, person(db, 2), club, cb, 8, "Bueno")


def test_club_review_also_appears_in_diary(db, admin, club):
    book = save_book(db, RAYUELA)
    cb = designate_book(db, admin, club, book)
    review = save_club_review(db, admin, club, cb, 9, "Genial")
    stored = db.scalar(select(ShelfEntry).where(ShelfEntry.user_id == admin.id))
    assert (stored.state, stored.half_stars) == ("read", 9)
    assert (review.club_book_id, review.half_stars, review.review) == (cb.id, 9, "Genial")


def test_progress_counts_members_with_review(db, admin, club):
    leo = person(db, 2)
    join_club(db, leo, club.invite_token)
    cb = designate_book(db, admin, club, save_book(db, RAYUELA))
    assert review_progress(db, cb) == (0, 2)
    save_club_review(db, admin, club, cb, 9, "Genial")
    assert review_progress(db, cb) == (1, 2)


def test_change_book_with_existing_reviews_keeps_them(db, admin, club):
    first = designate_book(db, admin, club, save_book(db, RAYUELA))
    save_club_review(db, admin, club, first, 9, "Genial")
    second = designate_book(db, admin, club, save_book(db, PARAMO))
    assert review_progress(db, second) == (0, 1)
    assert review_progress(db, first) == (1, 1)
    assert db.scalar(select(ShelfEntry.review).where(ShelfEntry.user_id == admin.id)) == "Genial"


# --- admins, leaving and removing --------------------------------------------------------


def test_creator_is_admin_and_joiner_is_not(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    assert is_admin(db, admin, club) and not is_admin(db, other, club)
    assert [m.user_id for m in club_members(db, club)] == [admin.id, other.id]


def test_members_list_puts_admins_first(db, admin, club):
    a, b = person(db, 2), person(db, 3)
    join_club(db, a, club.invite_token)
    join_club(db, b, club.invite_token)
    set_admin(db, admin, club, b, True)
    assert [m.user_id for m in club_members(db, club)] == [admin.id, b.id, a.id]


def test_an_admin_can_make_and_remove_admins(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    set_admin(db, admin, club, other, True)
    assert is_admin(db, other, club)
    set_admin(db, other, club, admin, False)  # the new admin can demote the creator
    assert not is_admin(db, admin, club) and is_admin(db, other, club)


def test_only_admins_can_change_roles(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    with pytest.raises(PermissionError):
        set_admin(db, other, club, other, True)


def test_the_last_admin_cannot_be_demoted(db, admin, club):
    with pytest.raises(ValueError):
        set_admin(db, admin, club, admin, False)


def test_roles_only_apply_to_members(db, admin, club):
    with pytest.raises(ValueError):
        set_admin(db, admin, club, person(db, 9), True)


def test_removing_a_member_keeps_their_club_reviews(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    cb = designate_book(db, admin, club, save_book(db, RAYUELA))
    db.add(ClubReview(club_book_id=cb.id, user_id=other.id, half_stars=8))
    db.flush()
    remove_member(db, admin, club, other)
    assert not is_member_of(db, other, club)
    assert db.scalar(select(func.count()).select_from(ClubReview)) == 1


def test_only_admins_remove_and_never_the_last_admin(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    with pytest.raises(PermissionError):
        remove_member(db, other, club, admin)
    with pytest.raises(ValueError):
        remove_member(db, admin, club, admin)


def test_removing_someone_who_is_not_a_member_is_an_error(db, admin, club):
    with pytest.raises(ValueError):
        remove_member(db, admin, club, person(db, 9))


def test_a_member_can_leave_and_come_back_as_a_plain_member(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    set_admin(db, admin, club, other, True)
    assert leave_club(db, other, club) is False
    join_club(db, other, club.invite_token)
    assert is_member_of(db, other, club) and not is_admin(db, other, club)


def test_the_last_admin_cannot_leave_while_others_remain(db, admin, club):
    join_club(db, person(db, 2), club.invite_token)
    with pytest.raises(ValueError):
        leave_club(db, admin, club)


def test_an_admin_can_leave_when_another_admin_remains(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    set_admin(db, admin, club, other, True)
    assert leave_club(db, admin, club) is False and members(db, club) == 1


def test_the_only_member_leaving_deletes_the_club_and_everything_in_it(db, admin, club):
    cb = designate_book(db, admin, club, save_book(db, RAYUELA))
    db.add(ClubReview(club_book_id=cb.id, user_id=admin.id, half_stars=6))
    db.flush()
    assert leave_club(db, admin, club) is True
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(ClubBook)) == 0
    assert db.scalar(select(func.count()).select_from(ClubReview)) == 0


def test_leaving_without_being_a_member_is_an_error(db, admin, club):
    with pytest.raises(ValueError):
        leave_club(db, person(db, 9), club)


# --- designating books and loading history -----------------------------------------------


def test_designating_records_designer_and_proposer_and_closes_the_previous(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    first = designate_book(db, admin, club, save_book(db, RAYUELA), proposed_by=admin)
    second = designate_book(db, admin, club, save_book(db, PARAMO), proposed_by=other)
    assert (second.chosen_by_id, second.proposed_by_id) == (admin.id, other.id)
    assert first.finished_at is not None and current_book(db, club).id == second.id


def test_the_open_book_is_always_first_even_if_a_closed_one_has_a_later_date(db, admin, club):
    from datetime import UTC, datetime, timedelta

    first = designate_book(db, admin, club, save_book(db, RAYUELA))
    second = designate_book(db, admin, club, save_book(db, PARAMO))
    first.finished_at = datetime.now(UTC) + timedelta(hours=1)  # clock skew on the closing stamp
    second.started_at = datetime.now(UTC)
    db.flush()
    assert [b.id for b in club_books(db, club)] == [second.id, first.id]


def test_designating_the_open_book_again_does_not_open_a_new_window(db, admin, club):
    book = save_book(db, RAYUELA)
    first = designate_book(db, admin, club, book)
    again = designate_book(db, admin, club, book, proposed_by=admin)
    assert again.id == first.id and again.proposed_by_id == admin.id
    assert len(club_books(db, club)) == 1


def test_the_proposer_must_be_a_member_and_the_designer_an_admin(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    with pytest.raises(ValueError):
        designate_book(db, admin, club, save_book(db, RAYUELA), proposed_by=person(db, 9))
    with pytest.raises(PermissionError):
        designate_book(db, other, club, save_book(db, RAYUELA))


def test_history_book_is_sorted_by_date_and_never_current(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    live = designate_book(db, admin, club, save_book(db, PARAMO))
    old = add_history_book(
        db, admin, club, save_book(db, RAYUELA), other, 3, 2025, {admin.id: 8, other.id: None}
    )
    assert old.is_history and old.chosen_by_id is None and old.proposed_by_id == other.id
    assert (old.started_at.year, old.started_at.month, old.started_at.day) == (2025, 3, 15)
    assert old.finished_at == old.started_at
    assert current_book(db, club).id == live.id
    assert [b.id for b in club_books(db, club)] == [live.id, old.id]
    reviews = list(db.scalars(select(ClubReview).where(ClubReview.club_book_id == old.id)))
    assert [(r.user_id, r.half_stars, r.late, r.entered_by_id) for r in reviews] == [
        (admin.id, 8, True, admin.id)
    ]
    assert reviews[0].read_at == old.started_at


@pytest.mark.parametrize(("month", "year"), [(0, 2025), (13, 2025), (5, 1899), (5, 3000)])
def test_history_rejects_impossible_dates(db, admin, club, month, year):
    with pytest.raises(ValueError):
        add_history_book(db, admin, club, save_book(db, RAYUELA), None, month, year, {})


def test_history_scores_must_be_valid_and_from_members(db, admin, club):
    book = save_book(db, RAYUELA)
    with pytest.raises(ValueError):
        add_history_book(db, admin, club, book, None, 1, 2025, {admin.id: 11})
    with pytest.raises(ValueError):
        add_history_book(db, admin, club, book, None, 1, 2025, {person(db, 9).id: 5})


def test_only_admins_load_history(db, admin, club):
    other = person(db, 2)
    join_club(db, other, club.invite_token)
    with pytest.raises(PermissionError):
        add_history_book(db, other, club, save_book(db, RAYUELA), None, 1, 2025, {})


def is_member_of(db, user, club) -> bool:
    return any(m.user_id == user.id for m in club_members(db, club))


# --- undoing a designation ---


def two_books(db):
    return save_book(db, RAYUELA), save_book(db, PARAMO)


def rows(db, club):
    return list(db.scalars(select(ClubBook).where(ClubBook.club_id == club.id)))


def test_undo_reopens_the_previous_book_with_its_reviews(db, admin, club):
    a, b = two_books(db)
    first = designate_book(db, admin, club, a, proposed_by=admin)
    save_club_review(db, admin, club, first, 8, "bien")
    wrong = designate_book(db, admin, club, b)
    reopened = undo_designation(db, admin, club, wrong.id)
    assert reopened.id == first.id and reopened.finished_at is None
    assert reopened.proposed_by_id == admin.id and review_progress(db, reopened) == (1, 1)
    assert [r.id for r in rows(db, club)] == [first.id]
    with pytest.raises(ValueError):
        undo_designation(db, admin, club, wrong.id)


def test_designating_the_previous_book_again_does_not_duplicate_it(db, admin, club):
    a, b = two_books(db)
    first = designate_book(db, admin, club, a, proposed_by=admin)
    designate_book(db, admin, club, b)
    again = designate_book(db, admin, club, a)
    assert again.id == first.id and again.finished_at is None
    assert again.proposed_by_id == admin.id and len(rows(db, club)) == 1


def test_undo_never_reopens_a_history_book(db, admin, club):
    a, b = two_books(db)
    add_history_book(db, admin, club, a, None, 3, 2025, {})
    current = designate_book(db, admin, club, b)
    assert previous_book(db, club) is None
    with pytest.raises(ValueError):
        undo_designation(db, admin, club, current.id)
    assert current_book(db, club).id == current.id and len(rows(db, club)) == 2


def test_only_an_admin_can_undo(db, admin, club):
    a, b = two_books(db)
    leo = person(db, 2)
    join_club(db, leo, club.invite_token)
    designate_book(db, admin, club, a)
    current = designate_book(db, admin, club, b)
    with pytest.raises(PermissionError):
        undo_designation(db, leo, club, current.id)


def test_redesignating_the_current_book_can_clear_the_proposer(db, admin, club):
    a, _ = two_books(db)
    designate_book(db, admin, club, a, proposed_by=admin)
    assert designate_book(db, admin, club, a).proposed_by_id is None


# --- blocking ---


def test_removed_can_return_but_blocked_cannot(db, admin, club):
    token = club.invite_token
    leo = person(db, 2)
    join_club(db, leo, token)
    remove_member(db, admin, club, leo)
    join_club(db, leo, token)
    assert is_member(db, leo, club)
    block_member(db, admin, club, leo)
    with pytest.raises(LookupError):
        join_club(db, leo, token)
    assert not is_member(db, leo, club) and club.invite_token == token
    assert [m.user_id for m in club_members(db, club)] == [admin.id]
    assert user_clubs(db, leo) == []


def test_blocked_member_keeps_reviews_but_is_not_counted(db, admin, club):
    a, _ = two_books(db)
    leo = person(db, 2)
    join_club(db, leo, club.invite_token)
    current = designate_book(db, admin, club, a)
    save_club_review(db, leo, club, current, 8, None)
    block_member(db, admin, club, leo)
    assert review_progress(db, current) == (0, 1)
    assert len(reviews_of(db, current)) == 1
    assert [s.user.id for s in member_stats(db, club)] == [admin.id]


def test_the_last_admin_cannot_be_blocked_and_blocked_rows_do_not_keep_a_club(db, admin, club):
    with pytest.raises(ValueError):
        block_member(db, admin, club, admin)
    leo = person(db, 2)
    join_club(db, leo, club.invite_token)
    block_member(db, admin, club, leo)
    club_id = club.id
    assert leave_club(db, admin, club) is True
    db.flush()
    db.expire_all()
    assert (
        db.scalar(select(func.count()).select_from(ClubMember).where(ClubMember.club_id == club_id))
        == 0
    )
