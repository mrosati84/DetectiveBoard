"""Symbol persistence."""

from typing import cast

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.db import symbol_accessible_by_user, symbol_belongs_to_user
from detectiveboard.models import Symbol
from detectiveboard.services.stacking import compact_if_needed, next_z_index
from detectiveboard.validation import QuotaExceededError

SYMBOL_RETURNING = (
    Symbol.id,
    Symbol.symbol_type,
    Symbol.color,
    Symbol.pos_x,
    Symbol.pos_y,
    Symbol.width,
    Symbol.height,
    Symbol.rotation,
    Symbol.z_index,
)

_UPDATABLE_SYMBOL_FIELDS = frozenset(
    {"symbol_type", "color", "pos_x", "pos_y", "width", "height", "rotation", "z_index"}
)


def symbol_is_owned(session: Session, symbol_id: int, user_id: int) -> bool:
    return symbol_belongs_to_user(session, symbol_id, user_id)


def symbol_is_accessible(session: Session, symbol_id: int, user_id: int) -> bool:
    return symbol_accessible_by_user(session, symbol_id, user_id)


def get_symbol_board_id(session: Session, symbol_id: int) -> int | None:
    row = session.execute(
        select(Symbol.board_id).where(Symbol.id == symbol_id)
    ).first()
    if row is None or row[0] is None:
        return None
    return cast("int", row[0])


def create_symbol(
    session: Session,
    board_id: int,
    symbol_type: str,
    color: str,
    pos_x: float,
    pos_y: float,
    *,
    width: float | None = None,
    height: float | None = None,
    rotation: float = 0.0,
    max_symbols: int | None = None,
) -> dict[str, object]:
    if max_symbols is not None:
        current_count = int(
            session.execute(
                select(func.count(Symbol.id)).where(Symbol.board_id == board_id)
            ).scalar_one()
        )
        if current_count >= max_symbols:
            raise QuotaExceededError(
                f"Symbol limit reached (max {max_symbols} symbols per board)"
            )
    z_index = next_z_index(session, board_id)
    row = session.execute(
        insert(Symbol)
        .values(
            board_id=board_id,
            symbol_type=symbol_type,
            color=color,
            pos_x=pos_x,
            pos_y=pos_y,
            width=width,
            height=height,
            rotation=rotation,
            z_index=z_index,
        )
        .returning(*SYMBOL_RETURNING)
    ).one()
    return row_to_dict(row)


def update_symbol(
    session: Session,
    symbol_id: int,
    updates: dict[str, object],
) -> dict[str, object]:
    clean = {
        key: value for key, value in updates.items() if key in _UPDATABLE_SYMBOL_FIELDS
    }
    if not clean:
        raise ValueError("Nothing to update")
    row = session.execute(
        update(Symbol)
        .where(Symbol.id == symbol_id)
        .values(**clean)
        .returning(*SYMBOL_RETURNING)
    ).one()
    if "z_index" in clean:
        board_id = get_symbol_board_id(session, symbol_id)
        if board_id is not None and compact_if_needed(session, board_id):
            row = session.execute(
                select(*SYMBOL_RETURNING).where(Symbol.id == symbol_id)
            ).one()
    return row_to_dict(row)


def delete_symbol(session: Session, symbol_id: int) -> None:
    _ = session.execute(delete(Symbol).where(Symbol.id == symbol_id))
