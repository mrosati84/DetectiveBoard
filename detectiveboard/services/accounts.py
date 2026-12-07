"""Account persistence for register/login/me and token revocation."""

from datetime import UTC, datetime

from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.models import RevokedToken, User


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


def is_token_revoked(session: Session, jti: str) -> bool:
    row = session.execute(
        select(RevokedToken.jti).where(RevokedToken.jti == jti)
    ).first()
    return row is not None


def revoke_token(
    session: Session, jti: str, user_id: int, expires_at: datetime
) -> None:
    """Record a revoked token JTI (idempotent) and prune expired entries."""
    session.execute(
        pg_insert(RevokedToken)
        .values(jti=jti, user_id=user_id, expires_at=expires_at)
        .on_conflict_do_nothing(index_elements=[RevokedToken.jti])
    )
    session.execute(
        delete(RevokedToken).where(RevokedToken.expires_at < datetime.now(UTC))
    )
