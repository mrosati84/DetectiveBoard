"""Note persistence."""

from typing import cast

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.db import note_accessible_by_user, note_belongs_to_user
from detectiveboard.models import Note
from detectiveboard.services.stacking import compact_if_needed, next_z_index
from detectiveboard.validation import QuotaExceededError

# Returned/selected column order matches the previous raw-SQL NOTE_FIELDS.
NOTE_RETURNING = (
    Note.id,
    Note.content,
    Note.pos_x,
    Note.pos_y,
    Note.z_index,
    Note.width,
    Note.height,
)

_UPDATABLE_NOTE_FIELDS = frozenset(
    {"content", "pos_x", "pos_y", "z_index", "width", "height"}
)


def note_is_owned(session: Session, note_id: int, user_id: int) -> bool:
    return note_belongs_to_user(session, note_id, user_id)


def note_is_accessible(session: Session, note_id: int, user_id: int) -> bool:
    return note_accessible_by_user(session, note_id, user_id)


def get_note_board_id(session: Session, note_id: int) -> int | None:
    row = session.execute(select(Note.board_id).where(Note.id == note_id)).first()
    if row is None or row[0] is None:
        return None
    return cast("int", row[0])


def create_note(
    session: Session,
    board_id: int,
    content: str,
    pos_x: float,
    pos_y: float,
    *,
    max_notes: int | None = None,
) -> dict[str, object]:
    if max_notes is not None:
        current_count = int(
            session.execute(
                select(func.count(Note.id)).where(Note.board_id == board_id)
            ).scalar_one()
        )
        if current_count >= max_notes:
            raise QuotaExceededError(
                f"Note limit reached (max {max_notes} notes per board)"
            )
    z_index = next_z_index(session, board_id)
    row = session.execute(
        insert(Note)
        .values(
            board_id=board_id,
            content=content,
            pos_x=pos_x,
            pos_y=pos_y,
            z_index=z_index,
        )
        .returning(*NOTE_RETURNING)
    ).one()
    return row_to_dict(row)


def update_note(
    session: Session,
    note_id: int,
    updates: dict[str, object],
) -> dict[str, object]:
    clean = {
        key: value for key, value in updates.items() if key in _UPDATABLE_NOTE_FIELDS
    }
    if not clean:
        raise ValueError("Niente da aggiornare")
    row = session.execute(
        update(Note)
        .where(Note.id == note_id)
        .values(**clean)
        .returning(*NOTE_RETURNING)
    ).one()
    if "z_index" in clean:
        board_id = get_note_board_id(session, note_id)
        if board_id is not None and compact_if_needed(session, board_id):
            row = session.execute(
                select(*NOTE_RETURNING).where(Note.id == note_id)
            ).one()
    return row_to_dict(row)


def delete_note(session: Session, note_id: int) -> None:
    _ = session.execute(delete(Note).where(Note.id == note_id))
