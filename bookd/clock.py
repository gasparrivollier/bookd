"""The reader's clock. The app speaks Rioplatense Spanish only, so "today" is Argentina's."""

from datetime import datetime, timedelta, timezone

LOCAL = timezone(timedelta(hours=-3))  # Argentina has no daylight saving time


def local_now() -> datetime:
    return datetime.now(LOCAL)
