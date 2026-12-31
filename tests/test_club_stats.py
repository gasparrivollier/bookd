import pytest

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.club_stats import book_average, club_summary, highlights, member_stats, rankings
from bookd.clubs import create_club, designate_book, join_club, remove_member
from bookd.models import ClubReview


def person(db, n):
    return upsert_google_user(db, f"st{n}", f"st{n}@example.com", f"Persona {n}")


def hit(n):
    return BookHit(f"OL{n}W", f"Libro {n:02d}", "Autora", None, 2000 + n)


@pytest.fixture
def world(db):
    """Three members; books 1-4 closed, book 5 open. Scores are half stars."""
    ana, beto, cris = person(db, 1), person(db, 2), person(db, 3)
    club = create_club(db, ana, "Club de prueba")
    join_club(db, beto, club.invite_token)
    join_club(db, cris, club.invite_token)
    books = []
    for n, proposer in zip(range(1, 6), (ana, beto, cris, ana, beto), strict=True):
        books.append(designate_book(db, ana, club, save_book(db, hit(n)), proposed_by=proposer))

    def rate(book, user, half_stars, text=None):
        db.add(
            ClubReview(club_book_id=book.id, user_id=user.id, half_stars=half_stars, review=text)
        )
        db.flush()

    return club, (ana, beto, cris), books, rate


def test_book_average_is_exact_and_counts_only_scores(db, world):
    _, (ana, beto, cris), books, rate = world
    rate(books[0], ana, 9)
    rate(books[0], beto, 8)
    rate(books[0], cris, None, "solo texto")
    assert book_average(db, books[0]) == (4.25, 2)
    assert book_average(db, books[1]) == (None, 0)


def test_summary_counts_only_closed_books(db, world):
    club, (ana, beto, cris), books, rate = world
    rate(books[0], ana, 10)
    rate(books[0], beto, 8)
    rate(books[1], ana, 7)
    rate(books[4], ana, 1)  # the open book is left out of the summary
    s = club_summary(db, club)
    assert (s.books, s.reviews, s.average) == (4, 3, pytest.approx((5 + 4 + 3.5) / 3))
    assert s.months >= 1


def test_empty_club_has_zeros(db):
    ana = person(db, 1)
    club = create_club(db, ana, "Vacío")
    s = club_summary(db, club)
    assert (s.books, s.reviews, s.average, s.months) == (0, 0, None, 0)
    assert rankings(db, club) == ([], [])


def test_rankings_need_two_scores_and_never_overlap(db, world):
    club, (ana, beto, cris), books, rate = world
    for book, scores in zip(books[:4], ((10, 10), (8, 9), (4, 3), (6,)), strict=True):
        for user, value in zip((ana, beto), scores, strict=False):
            rate(book, user, value)
    best, worst = rankings(db, club, limit=3)
    assert [b.club_book.id for b in best] == [books[0].id, books[1].id]
    assert [b.club_book.id for b in worst] == [books[2].id]  # "best" leaves some for "worst"
    assert books[3].id not in [b.club_book.id for b in best + worst]  # only 1 score


def test_rankings_split_when_there_are_enough_books(db, world):
    club, (ana, beto, cris), books, rate = world
    for book, value in zip(books[:4], (10, 8, 4, 2), strict=True):
        rate(book, ana, value)
        rate(book, beto, value)
    best, worst = rankings(db, club, limit=2)
    assert [b.club_book.id for b in best] == [books[0].id, books[1].id]
    assert [b.club_book.id for b in worst] == [books[3].id, books[2].id]
    assert best[0].average == 5.0 and best[0].raters == 2


def test_member_stats_and_exact_averages(db, world):
    club, (ana, beto, cris), books, rate = world
    rate(books[0], ana, 9)
    rate(books[1], ana, 8)
    rate(books[0], beto, None, "sin puntaje")
    stats = {m.user.id: m for m in member_stats(db, club)}
    assert (stats[ana.id].reviews, stats[ana.id].average, stats[ana.id].proposed) == (2, 4.25, 2)
    assert stats[ana.id].is_admin and not stats[beto.id].is_admin
    assert (stats[beto.id].reviews, stats[beto.id].average) == (1, None)
    assert stats[cris.id].reviews == 0 and stats[cris.id].proposed == 1


def test_ex_member_counts_in_the_book_but_not_in_member_stats(db, world):
    club, (ana, beto, cris), books, rate = world
    rate(books[0], beto, 10)
    rate(books[0], ana, 6)
    remove_member(db, ana, club, beto)
    assert book_average(db, books[0]) == (4.0, 2)
    assert beto.id not in [m.user.id for m in member_stats(db, club)]


def test_highlights(db, world):
    club, (ana, beto, cris), books, rate = world
    for book in books[:2]:
        rate(book, ana, 10)
        rate(book, beto, 4)
    top = highlights(db, club)
    assert top.highest.user.id == ana.id and top.toughest.user.id == beto.id
    assert top.best_book_proposer.id in (ana.id, beto.id)


def test_highlights_need_two_members_with_scores(db, world):
    club, (ana, *_), books, rate = world
    rate(books[0], ana, 10)
    top = highlights(db, club)
    assert (top.highest, top.toughest, top.best_book_proposer) == (None, None, None)


@pytest.mark.parametrize(
    "scores, best_n, worst_n", [((9, 4), 1, 1), ((9,), 1, 0), ((10, 9, 8, 7, 6, 5, 4), 3, 3)]
)
def test_rankings_fill_both_lists(db, scores, best_n, worst_n):
    ana, beto = person(db, 1), person(db, 2)
    club = create_club(db, ana, "Ranking")
    join_club(db, beto, club.invite_token)
    for n, score in enumerate(scores, 1):
        book = designate_book(db, ana, club, save_book(db, hit(n)))
        for user in (ana, beto):
            db.add(ClubReview(club_book_id=book.id, user_id=user.id, half_stars=score))
    designate_book(db, ana, club, save_book(db, hit(99)))
    db.flush()
    best, worst = rankings(db, club)
    assert (len(best), len(worst)) == (best_n, worst_n)
    assert not {s.club_book.id for s in best} & {s.club_book.id for s in worst}
