"""Board collaborator management: list, invite by exact username, and revoke."""

from datetime import datetime
from typing import cast

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.models import BoardCollaborator, User


def _serialize_collaborator(row_dict: dict[str, object]) -> dict[str, object]:
    created_at = row_dict.get("created_at")
    if isinstance(created_at, datetime):
        created_at_str = created_at.isoformat()
    else:
        created_at_str = str(created_at) if created_at is not None else ""
    return {
        "user_id": cast("int", row_dict["user_id"]),
        "username": cast("str", row_dict["username"]),
        "created_at": created_at_str,
    }


def list_collaborators(session: Session, board_id: int) -> list[dict[str, object]]:
    rows = session.execute(
        select(
            BoardCollaborator.user_id,
            User.email.label("username"),
            BoardCollaborator.created_at,
        )
        .select_from(BoardCollaborator)
        .join(User, User.id == BoardCollaborator.user_id)
        .where(BoardCollaborator.board_id == board_id)
        .order_by(BoardCollaborator.created_at.asc(), User.email.asc())
    ).all()
    return [_serialize_collaborator(row_to_dict(row)) for row in rows]


def get_owner_username(session: Session, owner_id: int) -> str | None:
    row = session.execute(select(User.email).where(User.id == owner_id)).first()
    if row is None:
        return None
    return cast("str", row[0])


def resolve_users_by_usernames(
    session: Session, usernames: list[str]
) -> dict[str, int]:
    """Return a mapping of username -> user_id for all existing usernames."""
    if not usernames:
        return {}
    rows = session.execute(
        select(User.id, User.email).where(User.email.in_(usernames))
    ).all()
    return {cast("str", row[1]): cast("int", row[0]) for row in rows}


def add_collaborators(
    session: Session, board_id: int, user_ids_by_username: dict[str, int]
) -> list[str]:
    """Insert collaborators idempotently and return the newly added usernames."""
    if not user_ids_by_username:
        return []
    values = [
        {"board_id": board_id, "user_id": user_id}
        for user_id in user_ids_by_username.values()
    ]
    inserted_rows = session.execute(
        pg_insert(BoardCollaborator)
        .values(values)
        .on_conflict_do_nothing(index_elements=["board_id", "user_id"])
        .returning(BoardCollaborator.user_id)
    ).all()
    inserted_ids = {cast("int", row[0]) for row in inserted_rows}
    return [
        username
        for username, user_id in user_ids_by_username.items()
        if user_id in inserted_ids
    ]


def revoke_collaborator(session: Session, board_id: int, user_id: int) -> bool:
    row = session.execute(
        delete(BoardCollaborator)
        .where(
            BoardCollaborator.board_id == board_id,
            BoardCollaborator.user_id == user_id,
        )
        .returning(BoardCollaborator.user_id)
    ).first()
    return row is not None


def revoke_collaborators(
    session: Session, board_id: int, user_ids: list[int]
) -> list[int]:
    if not user_ids:
        return []
    rows = session.execute(
        delete(BoardCollaborator)
        .where(
            BoardCollaborator.board_id == board_id,
            BoardCollaborator.user_id.in_(user_ids),
        )
        .returning(BoardCollaborator.user_id)
    ).all()
    return [cast("int", row[0]) for row in rows]
