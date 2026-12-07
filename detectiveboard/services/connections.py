"""Connection (red yarn) persistence."""

from typing import cast

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.db import card_accessible_by_user, card_belongs_to_user
from detectiveboard.models import Card, Connection


def both_cards_owned(
    session: Session,
    user_id: int,
    card_id_1: int,
    card_id_2: int,
) -> bool:
    return card_belongs_to_user(session, card_id_1, user_id) and card_belongs_to_user(
        session, card_id_2, user_id
    )


def both_cards_accessible(
    session: Session,
    user_id: int,
    card_id_1: int,
    card_id_2: int,
) -> bool:
    return card_accessible_by_user(
        session, card_id_1, user_id
    ) and card_accessible_by_user(session, card_id_2, user_id)


def get_shared_board_id(
    session: Session,
    card_id_1: int,
    card_id_2: int,
) -> int | None:
    """Return the board_id shared by both cards, or None if they differ or are missing."""
    rows = session.execute(
        select(Card.id, Card.board_id).where(Card.id.in_((card_id_1, card_id_2)))
    ).all()
    if card_id_1 == card_id_2:
        if len(rows) != 1 or rows[0][1] is None:
            return None
        return cast("int", rows[0][1])
    if len(rows) != 2:
        return None
    board_1, board_2 = rows[0][1], rows[1][1]
    if board_1 is None or board_1 != board_2:
        return None
    return cast("int", board_1)


def create_connection(
    session: Session, card_id_1: int, card_id_2: int
) -> dict[str, object]:
    if card_id_1 == card_id_2:
        raise ValueError("Cannot connect a card to itself")
    if get_shared_board_id(session, card_id_1, card_id_2) is None:
        raise ValueError("Cards must belong to the same board")
    row = session.execute(
        insert(Connection)
        .values(card_id_1=card_id_1, card_id_2=card_id_2)
        .returning(Connection.id, Connection.card_id_1, Connection.card_id_2)
    ).one()
    return row_to_dict(row)


def delete_connection(session: Session, card_id_1: int, card_id_2: int) -> int | None:
    row = session.execute(
        delete(Connection)
        .where(
            Connection.card_id_1 == card_id_1, Connection.card_id_2 == card_id_2
        )
        .returning(Connection.id)
    ).first()
    return cast("int", row[0]) if row is not None else None
