"""A late night in Argentina is already the next day in UTC: every screen shows the local one."""

from datetime import UTC, datetime

from bookd.auth import upsert_google_user
from bookd.catalog import BookHit, save_book
from bookd.diary import diary, group_by_month
from bookd.shelf import set_state
from bookd.shelf_view import build_view

LATE = datetime(2027, 1, 1, 1, 0, tzinfo=UTC)  # 31 December, 22:00 in Argentina


def test_diary_and_year_filters_use_the_local_day(db):
    ana = upsert_google_user(db, "s1", "ana@example.com", "Ana")
    entry = set_state(db, ana, save_book(db, BookHit("OL1W", "Rayuela", None, None, None)), "read")
    entry.read_at = entry.added_at = LATE
    db.flush()
    [(label, [row])] = group_by_month(diary(db, ana))
    assert (label, row.read_at.day) == ("Diciembre 2026", 31)
    view = build_view([entry], "read", {})
    assert (view.years_read, view.years_added) == ([2026], [2026])
    assert build_view([entry], "read", {"anio": "2026", "agregado": "2026"}).entries
