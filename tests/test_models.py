import pytest
from sqlalchemy.exc import IntegrityError

from bookd.models import Book, Follow, ShelfEntry, User


def make_user(db, n: int) -> User:
    user = User(
        email=f"u{n}@example.com", google_sub=f"sub{n}", display_name=f"User {n}", handle=f"user{n}"
    )
    db.add(user)
    db.flush()
    return user


def make_book(db, n: int = 1) -> Book:
    book = Book(open_library_id=f"OL{n}W", title=f"Book {n}")
    db.add(book)
    db.flush()
    return book


def test_shelf_entry_unique_per_user_and_book(db):
    user, book = make_user(db, 1), make_book(db)
    db.add(ShelfEntry(user_id=user.id, book_id=book.id, state="want"))
    db.flush()
    db.add(ShelfEntry(user_id=user.id, book_id=book.id, state="read"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_follow_rejects_self(db):
    user = make_user(db, 1)
    db.add(Follow(follower_id=user.id, followee_id=user.id))
    with pytest.raises(IntegrityError):
        db.flush()


@pytest.mark.parametrize("stars,ok", [(0, False), (11, False), (1, True), (10, True)])
def test_half_stars_range(db, stars, ok):
    user, book = make_user(db, 1), make_book(db)
    db.add(ShelfEntry(user_id=user.id, book_id=book.id, state="read", half_stars=stars))
    if ok:
        db.flush()
    else:
        with pytest.raises(IntegrityError):
            db.flush()


def test_state_must_be_known(db):
    user, book = make_user(db, 1), make_book(db)
    db.add(ShelfEntry(user_id=user.id, book_id=book.id, state="finished"))
    with pytest.raises(IntegrityError):
        db.flush()
