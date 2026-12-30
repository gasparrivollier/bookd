import re

import pytest
from sqlalchemy import select

from bookd.auth import upsert_google_user
from bookd.models import User
from bookd.social import follow, followers_count, followers_list, following_list


@pytest.fixture
def ana(client, db):
    client.get("/test/login", params={"email": "ana@example.com", "name": "Ana Pérez"})
    return db.scalar(select(User).where(User.email == "ana@example.com"))


@pytest.fixture
def people(db):
    return [
        upsert_google_user(db, f"s{i}", f"{n.lower()}@example.com", f"{n} Gómez")
        for i, n in enumerate(["Leo", "Mia", "Noa"], start=2)
    ]


def names(users):
    return [u.first_name for u in users]


def test_lists_and_counts_newest_first(db, ana, people):
    leo, mia, noa = people
    follow(db, ana, leo)
    follow(db, ana, mia)
    follow(db, noa, ana)
    follow(db, leo, ana)
    assert names(following_list(db, ana)) == ["Mia", "Leo"]
    assert names(followers_list(db, ana)) == ["Leo", "Noa"]
    assert followers_count(db, ana) == 2 and followers_count(db, mia) == 1


def test_following_page_links_to_each_profile_with_first_names_only(client, db, ana, people):
    leo, mia, _ = people
    follow(db, ana, leo)
    follow(db, ana, mia)
    html = client.get(f"/u/{ana.handle}/siguiendo").text
    assert f'href="/u/{leo.handle}"' in html and f'href="/u/{mia.handle}"' in html
    assert "Leo" in html and "Gómez" not in html


def test_followers_page_lists_who_follows(client, db, ana, people):
    leo, _, noa = people
    follow(db, leo, ana)
    html = client.get(f"/u/{ana.handle}/seguidores").text
    assert f'href="/u/{leo.handle}"' in html and f'href="/u/{noa.handle}"' not in html


def test_pages_work_for_other_people_too(client, db, ana, people):
    leo, mia, _ = people
    follow(db, leo, mia)
    html = client.get(f"/u/{leo.handle}/siguiendo").text
    assert f'href="/u/{mia.handle}"' in html and "Leo" in html


def test_empty_states(client, db, ana, people):
    own = client.get(f"/u/{ana.handle}/siguiendo").text
    assert "Todavía no seguís a nadie" in own
    assert "Todavía nadie te sigue" in client.get(f"/u/{ana.handle}/seguidores").text
    other = client.get(f"/u/{people[0].handle}/seguidores").text
    assert "Leo todavía no tiene seguidores" in other


def back_href(html):
    found = re.search(r'<a class="back" href="([^"]*)"', html)
    return found.group(1) if found else None


def test_back_goes_to_the_profile(client, db, ana, people):
    assert back_href(client.get(f"/u/{ana.handle}/siguiendo").text) == "/perfil"
    leo = people[0]
    assert back_href(client.get(f"/u/{leo.handle}/seguidores").text) == f"/u/{leo.handle}"


def test_unknown_handle_is_404_and_login_is_required(client, db, ana):
    assert client.get("/u/nadie-existe/siguiendo").status_code == 404
    client.cookies.clear()
    assert client.get(f"/u/{ana.handle}/siguiendo", follow_redirects=False).status_code != 200


def test_profile_stats_link_to_both_lists_and_count_followers(client, db, ana, people):
    leo, mia, _ = people
    follow(db, ana, leo)
    follow(db, mia, ana)
    html = client.get("/perfil").text
    assert f'href="/u/{ana.handle}/siguiendo"' in html
    assert f'href="/u/{ana.handle}/seguidores"' in html
    assert re.search(r"<b>1</b><span>seguidores</span>", html)
    assert re.search(r"<b>1</b><span>siguiendo</span>", html)
    other = client.get(f"/u/{leo.handle}").text
    assert f'href="/u/{leo.handle}/seguidores"' in other


def test_old_username_redirects_to_the_new_one_on_the_lists(client, db, ana):
    from bookd.usernames import change_username

    old = ana.handle
    change_username(db, ana, "ana_lee")
    db.commit()
    for page in ("siguiendo", "seguidores"):
        response = client.get(f"/u/{old}/{page}", follow_redirects=False)
        assert response.status_code == 301
        assert response.headers["location"] == f"/u/ana_lee/{page}"


def test_rows_show_the_username(client, db, ana, people):
    follow(db, ana, people[0])
    assert f"@{people[0].handle}" in client.get(f"/u/{ana.handle}/siguiendo").text
