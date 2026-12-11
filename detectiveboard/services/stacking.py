"""Unified stacking order (z_index) helpers for cards, notes, and symbols on a board."""

from typing import cast

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from detectiveboard.models import Card, Note, Symbol

Z_INDEX_COMPACT_THRESHOLD = 10_000


def get_board_max_z_index(session: Session, board_id: int) -> int:
    """Return the highest z_index across cards, notes, and symbols on ``board_id`` (0 if empty)."""
    card_max = session.execute(
        select(func.coalesce(func.max(Card.z_index), 0)).where(Card.board_id == board_id)
    ).scalar_one()
    note_max = session.execute(
        select(func.coalesce(func.max(Note.z_index), 0)).where(Note.board_id == board_id)
    ).scalar_one()
    symbol_max = session.execute(
        select(func.coalesce(func.max(Symbol.z_index), 0)).where(
            Symbol.board_id == board_id
        )
    ).scalar_one()
    return max(
        int(cast("int", card_max)),
        int(cast("int", note_max)),
        int(cast("int", symbol_max)),
    )


def compact_board_z_index(session: Session, board_id: int) -> int:
    """Renumber all cards, notes, and symbols on ``board_id`` to ``1..N`` preserving relative order.

    Runs inside the caller's open transaction and returns ``N``.
    """
    card_rows = session.execute(
        select(Card.id, Card.z_index).where(Card.board_id == board_id)
    ).all()
    note_rows = session.execute(
        select(Note.id, Note.z_index).where(Note.board_id == board_id)
    ).all()
    symbol_rows = session.execute(
        select(Symbol.id, Symbol.z_index).where(Symbol.board_id == board_id)
    ).all()

    # Sort by (z_index, kind_rank, id) where notes (0) < cards (1) < symbols (2) on ties.
    items: list[tuple[int, int, int, str]] = (
        [
            (int(cast("int", row[1])), 0, int(cast("int", row[0])), "note")
            for row in note_rows
        ]
        + [
            (int(cast("int", row[1])), 1, int(cast("int", row[0])), "card")
            for row in card_rows
        ]
        + [
            (int(cast("int", row[1])), 2, int(cast("int", row[0])), "symbol")
            for row in symbol_rows
        ]
    )
    items.sort(key=lambda entry: (entry[0], entry[1], entry[2]))

    for new_z, (old_z, _, item_id, kind) in enumerate(items, start=1):
        if old_z == new_z:
            continue
        if kind == "card":
            _ = session.execute(
                update(Card).where(Card.id == item_id).values(z_index=new_z)
            )
        elif kind == "note":
            _ = session.execute(
                update(Note).where(Note.id == item_id).values(z_index=new_z)
            )
        else:
            _ = session.execute(
                update(Symbol).where(Symbol.id == item_id).values(z_index=new_z)
            )

    return len(items)


def next_z_index(session: Session, board_id: int) -> int:
    """Return the next z_index for a new item on ``board_id``, compacting if needed."""
    max_z = get_board_max_z_index(session, board_id)
    if max_z >= Z_INDEX_COMPACT_THRESHOLD:
        max_z = compact_board_z_index(session, board_id)
    return max_z + 1


def compact_if_needed(session: Session, board_id: int) -> bool:
    """Compact ``board_id`` if its max z_index exceeds ``Z_INDEX_COMPACT_THRESHOLD``."""
    if get_board_max_z_index(session, board_id) > Z_INDEX_COMPACT_THRESHOLD:
        _ = compact_board_z_index(session, board_id)
        return True
    return False
