import zlib
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from fastapi.templating import Jinja2Templates

from bookd import clock

BASE_DIR = Path(__file__).parent


def stars(half_stars: int | None) -> str:
    """9 -> '★★★★½'. None -> ''."""
    if not half_stars:
        return ""
    return "★" * (half_stars // 2) + ("½" if half_stars % 2 else "")


def cover_hue(title: str) -> int:
    """A stable colour (0-359) for a book without a cover, from its title."""
    return zlib.crc32((title or "").encode()) % 360


def format_average(value: float | None) -> str:
    """An average as a number, never rounded to half a star: up to 2 decimals, no spare zeros,
    with a comma (4 · 4,5 · 4,33)."""
    if value is None:
        return "—"
    shown = f"{Decimal(str(value)).quantize(Decimal('0.01'), ROUND_HALF_UP):.2f}"
    return shown.rstrip("0").rstrip(".").replace(".", ",")


avg_stars = format_average  # filter name used by the templates


def ago(moment: datetime) -> str:
    """'hace 2 h', 'ayer', ... in Spanish."""
    seconds = (datetime.now(UTC) - moment).total_seconds()
    if seconds < 60:
        return "ahora"
    if seconds < 3600:
        return f"hace {int(seconds // 60)} min"
    if seconds < 86400:
        return f"hace {int(seconds // 3600)} h"
    if seconds < 2 * 86400:
        return "ayer"
    return f"hace {int(seconds // 86400)} d"


MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def day(moment: datetime) -> str:
    """'15 jun 2025'."""
    moment = moment.astimezone(clock.LOCAL)
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"


templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.filters["stars"] = stars
templates.env.filters["cover_hue"] = cover_hue
templates.env.filters["ago"] = ago
templates.env.filters["avg_stars"] = avg_stars
templates.env.filters["day"] = day
