"""What the review sheet (book page and club page share it) needs and accepts."""

import calendar
from datetime import date

from bookd import clock
from bookd.diary import MONTHS
from bookd.models import ShelfEntry


def sheet_context(entry: ShelfEntry | None, reread_mode: bool = False) -> dict:
    """The finish date to preselect, and whether to offer the re-read switch."""
    today = clock.local_now().date()
    read_date = today
    if entry is not None and entry.read_at is not None and not reread_mode:
        read_date = entry.read_at.astimezone(clock.LOCAL).date()
    has_prior = entry is not None and bool(entry.half_stars or entry.review or entry.past_reads)
    return {
        "today": today.isoformat(),
        "read_date": read_date,
        "this_year": today.year,
        "months": MONTHS,
        "reread_mode": reread_mode,
        "has_prior": has_prior,
    }


def parse_finish_date(dia: str = "", mes: str = "", anio: str = "", fecha: str = "") -> date | None:
    """From the day/month/year selects (a day the month lacks becomes its last one),
    or an ISO `fecha`. Blank means "not given". Raises ValueError when malformed."""
    if dia.strip() and mes.strip() and anio.strip():
        year, month = int(anio), int(mes)
        if not 1 <= month <= 12:
            raise ValueError("month out of range")
        last = calendar.monthrange(year, month)[1]
        return date(year, month, min(max(int(dia), 1), last))
    if fecha.strip():
        return date.fromisoformat(fecha.strip())
    return None
