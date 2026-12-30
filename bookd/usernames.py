"""Usernames (@handle): unique, chosen by the person, never derived from a surname."""

import re
import secrets
import unicodedata

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from bookd.models import User, UsernameAlias
from bookd.text import fold

PATTERN = re.compile(r"^[a-z0-9_]{3,20}$")
RULES = "Usá de 3 a 20 letras minúsculas, números o guion bajo."


def normalize(raw: str) -> str | None:
    """The canonical form of what someone typed, or None if it is not a valid username."""
    value = raw.strip().removeprefix("@").lower()
    return value if PATTERN.match(value) else None


def _taken(db: Session, handle: str, except_user: User | None = None) -> bool:
    owner = db.scalar(select(User.id).where(User.handle == handle))
    if owner is None:
        owner = db.scalar(select(UsernameAlias.user_id).where(UsernameAlias.handle == handle))
    return owner is not None and (except_user is None or owner != except_user.id)


def suggest(db: Session, display_name: str) -> str:
    """A free username from the first name only; a short number is added when it is taken."""
    parts = display_name.split()
    plain = unicodedata.normalize("NFKD", parts[0] if parts else "").encode("ascii", "ignore")
    base = re.sub(r"[^a-z0-9]", "", plain.decode().lower())[:14]
    if len(base) < 3:
        base = "lector"
    candidate = base
    while _taken(db, candidate):
        candidate = f"{base}{secrets.randbelow(9000) + 1000}"
    return candidate


def change_username(db: Session, user: User, raw: str) -> str | None:
    """Rename `user`. Returns an error message for the person, or None when it worked."""
    handle = normalize(raw)
    if handle is None:
        return RULES
    if handle == user.handle:
        return None
    if _taken(db, handle, except_user=user):
        return "Ese nombre de usuario ya está ocupado."
    db.execute(delete(UsernameAlias).where(UsernameAlias.handle == handle))
    db.add(UsernameAlias(handle=user.handle, user_id=user.id))
    user.handle = handle
    user.search_name = fold(f"{user.display_name} {handle}")
    db.flush()
    return None


def resolve(db: Session, handle: str) -> tuple[User, bool] | None:
    """The user behind a profile address, and whether the address is an old one."""
    user = db.scalar(select(User).where(User.handle == handle))
    if user is not None:
        return user, False
    owner = db.scalar(select(UsernameAlias.user_id).where(UsernameAlias.handle == handle))
    user = db.get(User, owner) if owner else None
    return (user, True) if user else None
