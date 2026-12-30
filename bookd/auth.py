from functools import lru_cache

from authlib.integrations.starlette_client import OAuth
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from bookd.config import get_settings
from bookd.db import get_db
from bookd.models import User
from bookd.text import fold
from bookd.usernames import suggest


@lru_cache
def get_oauth() -> OAuth:
    settings = get_settings()
    oauth = OAuth()
    oauth.register(
        name="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )
    return oauth


def upsert_google_user(db: Session, sub: str, email: str, name: str) -> User:
    user = db.scalar(select(User).where(User.google_sub == sub))
    if user is not None:
        return user
    display = name.strip() or email.split("@")[0]
    user = User(
        google_sub=sub,
        email=email,
        display_name=display,
        handle=suggest(db, display),
    )
    user.search_name = fold(f"{display} {user.handle}")
    db.add(user)
    db.flush()
    return user


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None


def require_user(user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise HTTPException(status_code=303, headers={"Location": "/ingresar"})
    return user
