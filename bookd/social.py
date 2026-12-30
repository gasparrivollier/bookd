from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from bookd.models import Follow, User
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


def search_people(db: Session, query: str, limit: int = 20) -> list[User]:
    needle = fold(query)
    if not needle:
        return []
    stmt = (
        select(User)
        .where(User.search_name.contains(needle, autoescape=True))
        .order_by(User.display_name)
        .limit(limit)
    )
    return list(db.scalars(stmt))
