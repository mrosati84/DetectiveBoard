"""Account persistence for register/login/me."""

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.models import User


def create_user(
    session: Session, username: str, password_hash: str
) -> dict[str, object]:
    row = session.execute(
        insert(User)
        .values(username=username, password_hash=password_hash)
        .returning(User.id, User.username)
    ).one()
    return row_to_dict(row)


def get_user_by_username(session: Session, username: str) -> dict[str, object] | None:
    row = session.execute(
        select(User.id, User.username, User.password_hash).where(
            User.username == username
        )
    ).first()
    if row is None:
        return None
    return row_to_dict(row)


def get_user_by_id(session: Session, user_id: int) -> dict[str, object] | None:
    row = session.execute(
        select(User.id, User.username).where(User.id == user_id)
    ).first()
    if row is None:
        return None
    return row_to_dict(row)
