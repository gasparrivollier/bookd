from pathlib import Path

from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).parent


def stars(half_stars: int | None) -> str:
    """9 -> '★★★★½'. None -> ''."""
    if not half_stars:
        return ""
    return "★" * (half_stars // 2) + ("½" if half_stars % 2 else "")


templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.filters["stars"] = stars
