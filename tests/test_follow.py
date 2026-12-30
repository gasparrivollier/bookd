import pytest
from sqlalchemy import func, select

from bookd.auth import upsert_google_user
from bookd.models import Follow
from bookd.social import follow, is_following, search_people, unfollow


@pytest.fixture
def ana(db):
    return upsert_google_user(db, "s1", "ana@example.com", "Ana")


@pytest.fixture
def leo(db):
    return upsert_google_user(db, "s2", "leo@example.com", "Leo")


def follows(db):
    return db.scalar(select(func.count()).select_from(Follow))


def test_follow_is_idempotent(db, ana, leo):
    follow(db, ana, leo)
    follow(db, ana, leo)
    assert follows(db) == 1 and is_following(db, ana, leo) and not is_following(db, leo, ana)


def test_follow_self_raises(db, ana):
    with pytest.raises(ValueError):
        follow(db, ana, ana)


def test_unfollow_removes_and_missing_is_noop(db, ana, leo):
    unfollow(db, ana, leo)
    follow(db, ana, leo)
    unfollow(db, ana, leo)
    assert follows(db) == 0


def test_search_people_accent_insensitive(db):
    upsert_google_user(db, "s1", "j@example.com", "José Álvarez")
    upsert_google_user(db, "s2", "m@example.com", "María")
    assert [u.display_name for u in search_people(db, "jose")] == ["José Álvarez"]
    assert [u.display_name for u in search_people(db, "ÁLVAREZ")] == ["José Álvarez"]


def test_search_people_matches_handle_and_ignores_wildcards(db):
    upsert_google_user(db, "s1", "j@example.com", "José Álvarez")
    assert len(search_people(db, "jose-alv")) == 1
    assert search_people(db, "%") == []
    assert search_people(db, "   ") == []
