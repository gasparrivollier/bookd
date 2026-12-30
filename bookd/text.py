import unicodedata


def fold(text: str) -> str:
    """Lowercase and strip accents, for accent-insensitive search."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().strip()
