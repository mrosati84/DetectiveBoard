"""Batch copy-paste persistence for cards, notes, symbols, and internal connections."""

from typing import cast

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.models import Card, Connection, Note, Symbol
from detectiveboard.services import cards as cards_service
from detectiveboard.services.cards import CARD_RETURNING
from detectiveboard.services.notes import NOTE_RETURNING
from detectiveboard.services.stacking import next_z_index
from detectiveboard.services.symbols import SYMBOL_RETURNING
from detectiveboard.services.uploads import delete_upload_file, duplicate_upload_file
from detectiveboard.validation import QuotaExceededError


def _check_quotas(
    session: Session,
    board_id: int,
    *,
    cards_count: int,
    notes_count: int,
    symbols_count: int,
    max_cards: int | None,
    max_notes: int | None,
    max_symbols: int | None,
) -> None:
    if cards_count > 0 and max_cards is not None:
        existing_cards = int(
            session.execute(
                select(func.count(Card.id)).where(Card.board_id == board_id)
            ).scalar_one()
        )
        if existing_cards + cards_count > max_cards:
            raise QuotaExceededError(
                f"Card limit reached (max {max_cards} cards per board)"
            )

    if notes_count > 0 and max_notes is not None:
        existing_notes = int(
            session.execute(
                select(func.count(Note.id)).where(Note.board_id == board_id)
            ).scalar_one()
        )
        if existing_notes + notes_count > max_notes:
            raise QuotaExceededError(
                f"Note limit reached (max {max_notes} notes per board)"
            )

    if symbols_count > 0 and max_symbols is not None:
        existing_symbols = int(
            session.execute(
                select(func.count(Symbol.id)).where(Symbol.board_id == board_id)
            ).scalar_one()
        )
        if existing_symbols + symbols_count > max_symbols:
            raise QuotaExceededError(
                f"Symbol limit reached (max {max_symbols} symbols per board)"
            )


def _assign_relative_z_indices(
    base_z: int,
    cards_spec: list[dict[str, object]],
    notes_spec: list[dict[str, object]],
    symbols_spec: list[dict[str, object]],
) -> dict[tuple[str, int], int]:
    """Assign consecutive z_index values starting at ``base_z`` preserving relative order."""
    entries: list[tuple[int, int, int, str]] = []
    # Match stacking.py tie-breaking: note (0) < card (1) < symbol (2).
    for idx, spec in enumerate(notes_spec):
        entries.append((cast("int", spec.get("z_index", 0)), 0, idx, "note"))
    for idx, spec in enumerate(cards_spec):
        entries.append((cast("int", spec.get("z_index", 0)), 1, idx, "card"))
    for idx, spec in enumerate(symbols_spec):
        entries.append((cast("int", spec.get("z_index", 0)), 2, idx, "symbol"))

    entries.sort(key=lambda item: (item[0], item[1], item[2]))
    return {
        (kind, idx): base_z + offset
        for offset, (_, _, idx, kind) in enumerate(entries)
    }


def paste_board_items(
    session: Session,
    board_id: int,
    user_id: int,
    cards_spec: list[dict[str, object]],
    notes_spec: list[dict[str, object]],
    symbols_spec: list[dict[str, object]],
    connections_spec: list[tuple[str, str]],
    *,
    upload_folder: str,
    max_cards: int | None = None,
    max_notes: int | None = None,
    max_symbols: int | None = None,
) -> tuple[dict[str, list[dict[str, object]]], list[str]]:
    """Atomically insert pasted items and internal connections onto ``board_id``.

    Enforces per-board quotas before duplicating any image files or inserting
    rows. Verifies ``card_is_accessible`` on every ``source_card_id`` before
    duplicating its image to prevent cross-user IDOR. Cleans up any newly
    duplicated image files if an exception occurs before returning.
    """
    _check_quotas(
        session,
        board_id,
        cards_count=len(cards_spec),
        notes_count=len(notes_spec),
        symbols_count=len(symbols_spec),
        max_cards=max_cards,
        max_notes=max_notes,
        max_symbols=max_symbols,
    )

    base_z = next_z_index(session, board_id)
    z_map = _assign_relative_z_indices(base_z, cards_spec, notes_spec, symbols_spec)

    created_image_paths: list[str] = []
    created_cards: list[dict[str, object]] = []
    created_notes: list[dict[str, object]] = []
    created_symbols: list[dict[str, object]] = []
    created_connections: list[dict[str, object]] = []
    key_to_card_id: dict[str, int] = {}

    try:
        for idx, spec in enumerate(cards_spec):
            image_path: str | None = None
            source_card_id = cast("int | None", spec.get("source_card_id"))
            if source_card_id is not None and cards_service.card_is_accessible(
                session, source_card_id, user_id
            ):
                src_image_path = cards_service.get_card_image_path(
                    session, source_card_id
                )
                if src_image_path:
                    dup_path = duplicate_upload_file(src_image_path, upload_folder)
                    if dup_path is not None:
                        image_path = dup_path
                        created_image_paths.append(dup_path)

            row = session.execute(
                insert(Card)
                .values(
                    board_id=board_id,
                    title=cast("str | None", spec.get("title")),
                    description=cast("str | None", spec.get("description")),
                    image_path=image_path,
                    pos_x=cast("float", spec["pos_x"]),
                    pos_y=cast("float", spec["pos_y"]),
                    pin_position=cast("str", spec["pin_position"]),
                    inactive=cast("bool", spec["inactive"]),
                    color=cast("str | None", spec.get("color")),
                    z_index=z_map[("card", idx)],
                    width=cast("float | None", spec.get("width")),
                    height=cast("float | None", spec.get("height")),
                )
                .returning(*CARD_RETURNING)
            ).one()
            card_dict = row_to_dict(row)
            created_cards.append(card_dict)

            client_key = cast("str | None", spec.get("client_key"))
            if client_key is not None:
                key_to_card_id[client_key] = cast("int", card_dict["id"])

        for idx, spec in enumerate(notes_spec):
            row = session.execute(
                insert(Note)
                .values(
                    board_id=board_id,
                    content=cast("str", spec["content"]),
                    pos_x=cast("float", spec["pos_x"]),
                    pos_y=cast("float", spec["pos_y"]),
                    z_index=z_map[("note", idx)],
                    width=cast("float | None", spec.get("width")),
                    height=cast("float | None", spec.get("height")),
                )
                .returning(*NOTE_RETURNING)
            ).one()
            created_notes.append(row_to_dict(row))

        for idx, spec in enumerate(symbols_spec):
            row = session.execute(
                insert(Symbol)
                .values(
                    board_id=board_id,
                    symbol_type=cast("str", spec["symbol_type"]),
                    color=cast("str", spec["color"]),
                    pos_x=cast("float", spec["pos_x"]),
                    pos_y=cast("float", spec["pos_y"]),
                    width=cast("float | None", spec.get("width")),
                    height=cast("float | None", spec.get("height")),
                    rotation=cast("float", spec["rotation"]),
                    z_index=z_map[("symbol", idx)],
                )
                .returning(*SYMBOL_RETURNING)
            ).one()
            created_symbols.append(row_to_dict(row))

        seen_pairs: set[tuple[int, int]] = set()
        for from_key, to_key in connections_spec:
            id1 = key_to_card_id[from_key]
            id2 = key_to_card_id[to_key]
            if id1 == id2:
                continue
            if id1 > id2:
                id1, id2 = id2, id1
            if (id1, id2) in seen_pairs:
                continue
            seen_pairs.add((id1, id2))
            row = session.execute(
                insert(Connection)
                .values(card_id_1=id1, card_id_2=id2)
                .returning(
                    Connection.id, Connection.card_id_1, Connection.card_id_2
                )
            ).one()
            created_connections.append(row_to_dict(row))
    except Exception:
        for path in created_image_paths:
            _ = delete_upload_file(path, upload_folder)
        raise

    return (
        {
            "cards": created_cards,
            "notes": created_notes,
            "symbols": created_symbols,
            "connections": created_connections,
        },
        created_image_paths,
    )
