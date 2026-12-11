"""Board persistence and board payload assembly."""

from typing import Any, cast

from sqlalchemy import case, delete, exists, func, insert, or_, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session, aliased

from detectiveboard.database import row_to_dict
from detectiveboard.db import board_belongs_to_user, user_can_access_board
from detectiveboard.models import (
    Board,
    BoardCollaborator,
    Card,
    Connection,
    Note,
    Symbol,
    User,
)
from detectiveboard.services.cards import CARD_RETURNING
from detectiveboard.services.notes import NOTE_RETURNING
from detectiveboard.services.stacking import compact_if_needed
from detectiveboard.services.symbols import SYMBOL_RETURNING
from detectiveboard.validation import QuotaExceededError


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
            func.coalesce(User.username, "").label("owner_username"),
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


def create_board(
    session: Session,
    user_id: int,
    name: str,
    *,
    max_boards: int | None = None,
) -> dict[str, object]:
    if max_boards is not None:
        current_count = int(
            session.execute(
                select(func.count(Board.id)).where(Board.user_id == user_id)
            ).scalar_one()
        )
        if current_count >= max_boards:
            raise QuotaExceededError(
                f"Board limit reached (max {max_boards} boards per user)"
            )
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

    symbol_rows = session.execute(
        select(*SYMBOL_RETURNING)
        .where(Symbol.board_id == board_id)
        .order_by(Symbol.z_index.asc(), Symbol.id.asc())
    ).all()
    symbols = [row_to_dict(row) for row in symbol_rows]

    return {
        "cards": cards,
        "connections": connections,
        "notes": notes,
        "symbols": symbols,
    }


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
            func.coalesce(User.username, "").label("owner_username"),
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


def list_board_card_image_paths(session: Session, board_id: int) -> list[str]:
    rows = session.execute(
        select(Card.image_path).where(
            Card.board_id == board_id,
            Card.image_path.is_not(None),
        )
    ).all()
    return [cast("str", row[0]) for row in rows if row[0]]


def delete_board(session: Session, board_id: int, user_id: int) -> None:
    _ = session.execute(
        delete(Board).where(Board.id == board_id, Board.user_id == user_id)
    )


def _dedupe_position_entries(
    entries: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Deduplicate position entries by ``id`` with last-write-wins semantics.

    Preserves first-seen ordering and retains an earlier ``z_index`` if a later
    entry for the same ``id`` omits it.
    """
    deduped: dict[int, dict[str, object]] = {}
    for entry in entries:
        item_id = cast("int", entry["id"])
        prev = deduped.get(item_id)
        merged: dict[str, object] = {
            "id": item_id,
            "pos_x": entry["pos_x"],
            "pos_y": entry["pos_y"],
        }
        if "z_index" in entry:
            merged["z_index"] = entry["z_index"]
        elif prev is not None and "z_index" in prev:
            merged["z_index"] = prev["z_index"]
        deduped[item_id] = merged
    return list(deduped.values())


def _batch_update_positions(
    session: Session,
    model: type[Card] | type[Note] | type[Symbol],
    returning_cols: tuple[InstrumentedAttribute[Any], ...],
    board_id: int,
    entries: list[dict[str, object]],
) -> tuple[list[dict[str, object]], bool]:
    if not entries:
        return [], False

    deduped = _dedupe_position_entries(entries)
    ordered_ids = [cast("int", e["id"]) for e in deduped]
    pos_x_map = {cast("int", e["id"]): e["pos_x"] for e in deduped}
    pos_y_map = {cast("int", e["id"]): e["pos_y"] for e in deduped}
    z_index_map = {
        cast("int", e["id"]): e["z_index"] for e in deduped if "z_index" in e
    }

    vals: dict[str, object] = {
        "pos_x": case(pos_x_map, value=model.id, else_=model.pos_x),
        "pos_y": case(pos_y_map, value=model.id, else_=model.pos_y),
    }
    z_index_touched = bool(z_index_map)
    if z_index_touched:
        vals["z_index"] = case(z_index_map, value=model.id, else_=model.z_index)

    rows = session.execute(
        update(model)
        .where(model.board_id == board_id, model.id.in_(ordered_ids))
        .values(**vals)
        .returning(*returning_cols)
    ).all()
    by_id = {cast("int", r[0]): row_to_dict(r) for r in rows}
    updated = [by_id[eid] for eid in ordered_ids if eid in by_id]
    return updated, z_index_touched


def update_item_positions(
    session: Session,
    board_id: int,
    card_updates: list[dict[str, object]],
    note_updates: list[dict[str, object]],
    symbol_updates: list[dict[str, object]] | None = None,
) -> dict[str, list[dict[str, object]]]:
    """Atomically update positions (and optional z_index) for cards, notes, and symbols on a board.

    Uses a single batched ``UPDATE ... SET col = CASE id ...`` statement per
    item type. Items that no longer exist or do not belong to ``board_id`` are
    skipped.
    """
    updated_cards, cards_z_touched = _batch_update_positions(
        session, Card, CARD_RETURNING, board_id, card_updates
    )
    updated_notes, notes_z_touched = _batch_update_positions(
        session, Note, NOTE_RETURNING, board_id, note_updates
    )
    updated_symbols, symbols_z_touched = _batch_update_positions(
        session, Symbol, SYMBOL_RETURNING, board_id, symbol_updates or []
    )
    z_index_touched = cards_z_touched or notes_z_touched or symbols_z_touched

    if z_index_touched and compact_if_needed(session, board_id):
        if updated_cards:
            card_ids = [cast("int", c["id"]) for c in updated_cards]
            rows = session.execute(
                select(*CARD_RETURNING).where(
                    Card.board_id == board_id, Card.id.in_(card_ids)
                )
            ).all()
            by_id = {cast("int", r[0]): row_to_dict(r) for r in rows}
            updated_cards = [by_id[cid] for cid in card_ids if cid in by_id]
        if updated_notes:
            note_ids = [cast("int", n["id"]) for n in updated_notes]
            rows = session.execute(
                select(*NOTE_RETURNING).where(
                    Note.board_id == board_id, Note.id.in_(note_ids)
                )
            ).all()
            by_id = {cast("int", r[0]): row_to_dict(r) for r in rows}
            updated_notes = [by_id[nid] for nid in note_ids if nid in by_id]
        if updated_symbols:
            symbol_ids = [cast("int", s["id"]) for s in updated_symbols]
            rows = session.execute(
                select(*SYMBOL_RETURNING).where(
                    Symbol.board_id == board_id, Symbol.id.in_(symbol_ids)
                )
            ).all()
            by_id = {cast("int", r[0]): row_to_dict(r) for r in rows}
            updated_symbols = [by_id[sid] for sid in symbol_ids if sid in by_id]

    return {
        "cards": updated_cards,
        "notes": updated_notes,
        "symbols": updated_symbols,
    }
