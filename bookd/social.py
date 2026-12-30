from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from bookd.models import Book, Follow, ShelfEntry, User
from bookd.text import fold


def follow(db: Session, follower: User, followee: User) -> None:
    if follower.id == followee.id:
        raise ValueError("cannot follow yourself")
    if not is_following(db, follower, followee):
        db.add(Follow(follower_id=follower.id, followee_id=followee.id))
        db.flush()


def unfollow(db: Session, follower: User, followee: User) -> None:
    db.execute(
        delete(Follow).where(Follow.follower_id == follower.id, Follow.followee_id == followee.id)
    )


def is_following(db: Session, follower: User, followee: User) -> bool:
    return (
        db.scalar(
            select(Follow.id).where(
                Follow.follower_id == follower.id, Follow.followee_id == followee.id
            )
        )
        is not None
    )


def following_count(db: Session, user: User) -> int:
    return db.scalar(select(func.count()).select_from(Follow).where(Follow.follower_id == user.id))


def followers_count(db: Session, user: User) -> int:
    return db.scalar(select(func.count()).select_from(Follow).where(Follow.followee_id == user.id))


def following_list(db: Session, user: User, limit: int = 500) -> list[User]:
    """People `user` follows, newest follow first."""
    stmt = (
        select(User)
        .join(Follow, Follow.followee_id == User.id)
        .where(Follow.follower_id == user.id)
        .order_by(Follow.created_at.desc(), Follow.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt))


def followers_list(db: Session, user: User, limit: int = 500) -> list[User]:
    """People who follow `user`, newest follow first."""
    stmt = (
        select(User)
        .join(Follow, Follow.follower_id == User.id)
        .where(Follow.followee_id == user.id)
        .order_by(Follow.created_at.desc(), Follow.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt))


def search_people(db: Session, query: str, limit: int = 20) -> list[User]:
    needle = fold(query).removeprefix("@")
    if not needle:
        return []
    stmt = (
        select(User)
        .where(User.search_name.contains(needle, autoescape=True))
        .order_by((User.handle == needle).desc(), User.display_name)
        .limit(limit)
    )
    return list(db.scalars(stmt))


@dataclass(frozen=True)
class FeedItem:
    user: User
    book: Book
    kind: Literal["finished", "want"]
    half_stars: int | None
    at: datetime


def feed(db: Session, user: User, limit: int = 30) -> list[FeedItem]:
    """News from people `user` follows: finished books and books added to want to read."""
    items: list[FeedItem] = []
    for state, kind in (("read", "finished"), ("want", "want")):
        when = func.coalesce(
            ShelfEntry.read_at if state == "read" else ShelfEntry.want_at, ShelfEntry.updated_at
        )
        rows = db.execute(
            select(ShelfEntry, when)
            .join(Follow, Follow.followee_id == ShelfEntry.user_id)
            .where(
                Follow.follower_id == user.id,
                ShelfEntry.state == state,
                ShelfEntry.imported.is_(False),
            )
            .order_by(when.desc())
            .limit(limit)
        )
        items += [
            FeedItem(e.user, e.book, kind, e.half_stars if kind == "finished" else None, at)
            for e, at in rows
        ]
    items.sort(key=lambda item: item.at, reverse=True)
    return items[:limit]
