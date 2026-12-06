"""Board persistence and board payload assembly."""

from typing import cast

from sqlalchemy import delete, exists, func, insert, or_, select, update
from sqlalchemy.orm import Session, aliased

from detectiveboard.database import row_to_dict
from detectiveboard.db import board_belongs_to_user, user_can_access_board
from detectiveboard.models import Board, BoardCollaborator, Card, Connection, Note, User
from detectiveboard.services.cards import CARD_RETURNING
from detectiveboard.services.notes import NOTE_RETURNING


def board_is_owned(session: Session, board_id: int, user_id: int) -> bool:
    return board_belongs_to_user(session, board_id, user_id)


def board_is_accessible(session: Session, board_id: int, user_id: int) -> bool:
    return user_can_access_board(session, board_id, user_id)


def get_board_meta(session: Session, board_id: int) -> tuple[str, int | None] | None:
    """Return ``(board_name, owner_id)`` for ``board_id``, or ``None`` if absent."""
    row = session.execute(
        select(Board.name, Board.user_id).where(Board.id == board_id)
    ).first()
    if row is None:
        return None
    return cast("str", row[0]), cast("int | None", row[1])


def _collab_count_subquery():
    return (
        select(func.count(BoardCollaborator.id))
        .where(BoardCollaborator.board_id == Board.id)
        .correlate(Board)
        .scalar_subquery()
    )


def _is_collaborator_exists(user_id: int):
    return exists(
        select(BoardCollaborator.id).where(
            BoardCollaborator.board_id == Board.id,
            BoardCollaborator.user_id == user_id,
        )
    )


def list_boards(session: Session, user_id: int) -> list[dict[str, object]]:
    collab_count = _collab_count_subquery()
    rows = session.execute(
        select(
            Board.id,
            Board.name,
            Board.created_at,
            (Board.user_id == user_id).label("is_owner"),
            func.coalesce(User.email, "").label("owner_username"),
            collab_count.label("collaborators_count"),
        )
        .select_from(Board)
        .outerjoin(User, User.id == Board.user_id)
        .where(or_(Board.user_id == user_id, _is_collaborator_exists(user_id)))
        .order_by(Board.created_at.desc())
    ).all()
    results: list[dict[str, object]] = []
    for row in rows:
        item = row_to_dict(row)
        item["is_owner"] = bool(item["is_owner"])
        item["owner_username"] = cast("str", item["owner_username"] or "")
        item["collaborators_count"] = int(cast("int", item["collaborators_count"] or 0))
        results.append(item)
    return results


def create_board(session: Session, user_id: int, name: str) -> dict[str, object]:
    row = session.execute(
        insert(Board)
        .values(name=name, user_id=user_id)
        .returning(Board.id, Board.name, Board.created_at)
    ).one()
    return row_to_dict(row)


def board_contents(session: Session, board_id: int) -> dict[str, object]:
    card_rows = session.execute(
        select(*CARD_RETURNING)
        .where(Card.board_id == board_id)
        .order_by(Card.z_index.asc(), Card.id.asc())
    ).all()
    cards = [row_to_dict(row) for row in card_rows]

    card_1 = aliased(Card)
    card_2 = aliased(Card)
    connection_rows = session.execute(
        select(Connection.id, Connection.card_id_1, Connection.card_id_2)
        .select_from(Connection)
        .join(card_1, card_1.id == Connection.card_id_1)
        .join(card_2, card_2.id == Connection.card_id_2)
        .where(card_1.board_id == board_id, card_2.board_id == board_id)
    ).all()
    connections = [row_to_dict(row) for row in connection_rows]

    note_rows = session.execute(
        select(*NOTE_RETURNING)
        .where(Note.board_id == board_id)
        .order_by(Note.z_index.asc(), Note.id.asc())
    ).all()
    notes = [row_to_dict(row) for row in note_rows]

    return {"cards": cards, "connections": connections, "notes": notes}


def get_board(
    session: Session, board_id: int, user_id: int
) -> dict[str, object] | None:
    collab_count = _collab_count_subquery()
    row = session.execute(
        select(
            Board.id,
            Board.name,
            Board.share_token,
            (Board.user_id == user_id).label("is_owner"),
            func.coalesce(User.email, "").label("owner_username"),
            collab_count.label("collaborators_count"),
        )
        .select_from(Board)
        .outerjoin(User, User.id == Board.user_id)
        .where(
            Board.id == board_id,
            or_(Board.user_id == user_id, _is_collaborator_exists(user_id)),
        )
    ).first()
    if row is None:
        return None
    board_dict = row_to_dict(row)
    is_owner = bool(board_dict["is_owner"])
    board_dict["is_owner"] = is_owner
    board_dict["owner_username"] = cast("str", board_dict["owner_username"] or "")
    board_dict["collaborators_count"] = int(
        cast("int", board_dict["collaborators_count"] or 0)
    )
    if not is_owner:
        board_dict.pop("share_token", None)
    return {"board": board_dict, **board_contents(session, board_id)}


def rename_board(
    session: Session, board_id: int, user_id: int, name: str
) -> dict[str, object] | None:
    row = session.execute(
        update(Board)
        .where(Board.id == board_id, Board.user_id == user_id)
        .values(name=name)
        .returning(Board.id, Board.name)
    ).first()
    if row is None:
        return None
    return row_to_dict(row)


def delete_board(session: Session, board_id: int, user_id: int) -> None:
    _ = session.execute(
        delete(Board).where(Board.id == board_id, Board.user_id == user_id)
    )
