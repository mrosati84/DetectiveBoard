"""Card persistence."""

from typing import cast

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.db import card_accessible_by_user, card_belongs_to_user
from detectiveboard.models import Card
from detectiveboard.services.stacking import compact_if_needed, next_z_index
from detectiveboard.validation import QuotaExceededError

# Returned/selected column order matches the previous raw-SQL CARD_FIELDS.
CARD_RETURNING = (
    Card.id,
    Card.title,
    Card.description,
    Card.image_path,
    Card.pos_x,
    Card.pos_y,
    Card.pin_position,
    Card.inactive,
    Card.color,
    Card.z_index,
    Card.width,
    Card.height,
)

_UPDATABLE_CARD_FIELDS = frozenset(
    {
        "title",
        "description",
        "pos_x",
        "pos_y",
        "pin_position",
        "inactive",
        "color",
        "image_path",
        "z_index",
        "width",
        "height",
    }
)


def card_is_owned(session: Session, card_id: int, user_id: int) -> bool:
    return card_belongs_to_user(session, card_id, user_id)


def card_is_accessible(session: Session, card_id: int, user_id: int) -> bool:
    return card_accessible_by_user(session, card_id, user_id)


def get_card_board_id(session: Session, card_id: int) -> int | None:
    row = session.execute(select(Card.board_id).where(Card.id == card_id)).first()
    if row is None or row[0] is None:
        return None
    return cast("int", row[0])


def get_card_image_path(session: Session, card_id: int) -> str | None:
    row = session.execute(select(Card.image_path).where(Card.id == card_id)).first()
    if row is None or row[0] is None:
        return None
    return cast("str", row[0])


def get_card_title_and_image(
    session: Session, card_id: int
) -> tuple[str | None, str | None] | None:
    row = session.execute(
        select(Card.title, Card.image_path).where(Card.id == card_id)
    ).first()
    if row is None:
        return None
    return cast("str | None", row[0]), cast("str | None", row[1])


def create_card(
    session: Session,
    board_id: int,
    title: str | None,
    description: str | None,
    pos_x: float,
    pos_y: float,
    pin_position: str,
    inactive: bool,
    color: str | None,
    image_path: str | None,
    *,
    width: float | None = None,
    height: float | None = None,
    max_cards: int | None = None,
) -> dict[str, object]:
    if max_cards is not None:
        current_count = int(
            session.execute(
                select(func.count(Card.id)).where(Card.board_id == board_id)
            ).scalar_one()
        )
        if current_count >= max_cards:
            raise QuotaExceededError(
                f"Card limit reached (max {max_cards} cards per board)"
            )
    z_index = next_z_index(session, board_id)
    row = session.execute(
        insert(Card)
        .values(
            board_id=board_id,
            title=title,
            description=description,
            image_path=image_path,
            pos_x=pos_x,
            pos_y=pos_y,
            pin_position=pin_position,
            inactive=inactive,
            color=color,
            z_index=z_index,
            width=width,
            height=height,
        )
        .returning(*CARD_RETURNING)
    ).one()
    return row_to_dict(row)


def update_card(
    session: Session,
    card_id: int,
    updates: dict[str, object],
) -> dict[str, object]:
    clean = {
        key: value for key, value in updates.items() if key in _UPDATABLE_CARD_FIELDS
    }
    if not clean:
        raise ValueError("Nothing to update")
    row = session.execute(
        update(Card)
        .where(Card.id == card_id)
        .values(**clean)
        .returning(*CARD_RETURNING)
    ).one()
    if "z_index" in clean:
        board_id = get_card_board_id(session, card_id)
        if board_id is not None and compact_if_needed(session, board_id):
            row = session.execute(
                select(*CARD_RETURNING).where(Card.id == card_id)
            ).one()
    return row_to_dict(row)


def delete_card(session: Session, card_id: int) -> None:
    _ = session.execute(delete(Card).where(Card.id == card_id))


__all__ = [
    "CARD_RETURNING",
    "card_is_accessible",
    "card_is_owned",
    "create_card",
    "delete_card",
    "get_card_board_id",
    "get_card_image_path",
    "get_card_title_and_image",
    "update_card",
]
