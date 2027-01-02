"""Board API endpoints."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify, request

from detectiveboard.auth import current_user_id, json_body, require_auth
from detectiveboard.config import (
    BOARD_NAME_MAX_LEN,
    CARD_DESCRIPTION_MAX_LEN,
    CARD_MAX_HEIGHT,
    CARD_MAX_WIDTH,
    CARD_MIN_HEIGHT,
    CARD_MIN_WIDTH,
    CARD_TITLE_MAX_LEN,
    DEFAULT_SYMBOL_COLOR,
    MAX_BATCH_POSITION_ITEMS,
    MAX_PASTE_CONNECTIONS,
    MAX_PASTE_ITEMS,
    NOTE_CONTENT_MAX_LEN,
    NOTE_MAX_HEIGHT,
    NOTE_MAX_WIDTH,
    NOTE_MIN_HEIGHT,
    NOTE_MIN_WIDTH,
    SYMBOL_MAX_HEIGHT,
    SYMBOL_MAX_WIDTH,
    SYMBOL_MIN_HEIGHT,
    SYMBOL_MIN_WIDTH,
)
from detectiveboard.database import db_session
from detectiveboard.realtime import (
    close_board_room,
    emit_board_event,
    emit_user_event,
    evict_user_from_board,
)
from detectiveboard.services import boards as boards_service
from detectiveboard.services import collaborators as collaborators_service
from detectiveboard.services import notifications as notifications_service
from detectiveboard.services import paste as paste_service
from detectiveboard.services.uploads import delete_upload_file
from detectiveboard.validation import (
    InvalidRequestError,
    optional_str,
    parse_bool,
    parse_finite_float,
    parse_int,
    require_str,
    validate_card_color,
    validate_dimension,
    validate_pin_position,
    validate_symbol_color,
    validate_symbol_rotation,
    validate_symbol_type,
)

bp = Blueprint("boards", __name__)


@bp.route("/api/boards", methods=["GET"])
@require_auth
def list_boards() -> Response:
    with db_session() as session:
        boards = boards_service.list_boards(session, current_user_id())
    return jsonify(boards)


@bp.route("/api/boards", methods=["POST"])
@require_auth
def create_board() -> tuple[Response, int]:
    data = json_body()
    name = require_str(
        data,
        "name",
        strip=True,
        missing_message="Name is required",
        max_length=BOARD_NAME_MAX_LEN,
        too_long_message=(
            f"Board name must be at most {BOARD_NAME_MAX_LEN} characters"
        ),
    )
    max_boards = cast("int", current_app.config["MAX_BOARDS_PER_USER"])
    with db_session() as session:
        board = boards_service.create_board(
            session, current_user_id(), name, max_boards=max_boards
        )
        session.commit()
    return jsonify(board), 201


@bp.route("/api/boards/<int:board_id>", methods=["GET"])
@require_auth
def get_board(board_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        board = boards_service.get_board(session, board_id, current_user_id())
    if board is None:
        return jsonify({"error": "Board not found"}), 404
    return jsonify(board)


@bp.route("/api/boards/<int:board_id>", methods=["PATCH"])
@require_auth
def rename_board(board_id: int) -> Response | tuple[Response, int]:
    data = json_body()
    name = require_str(
        data,
        "name",
        strip=True,
        missing_message="Name is required",
        max_length=BOARD_NAME_MAX_LEN,
        too_long_message=(
            f"Board name must be at most {BOARD_NAME_MAX_LEN} characters"
        ),
    )
    with db_session() as session:
        board = boards_service.rename_board(session, board_id, current_user_id(), name)
        session.commit()
    if board is None:
        return jsonify({"error": "Board not found"}), 404
    emit_board_event(
        board_id,
        "board:renamed",
        {"board_id": board_id, "name": board["name"]},
    )
    return jsonify(board)


@bp.route("/api/boards/<int:board_id>", methods=["DELETE"])
@require_auth
def delete_board(board_id: int) -> Response | tuple[Response, int]:
    user_id = current_user_id()
    with db_session() as session:
        if not boards_service.board_is_owned(session, board_id, user_id):
            if boards_service.board_is_accessible(session, board_id, user_id):
                return jsonify(
                    {"error": "Only the board owner can delete this board"}
                ), 403
            return jsonify({"success": True})
        board_meta = boards_service.get_board_meta(session, board_id)
        board_name = board_meta[0] if board_meta is not None else ""
        collaborator_user_ids = [
            cast("int", collab["user_id"])
            for collab in collaborators_service.list_collaborators(session, board_id)
        ]
        image_paths = boards_service.list_board_card_image_paths(session, board_id)
        boards_service.delete_board(session, board_id, user_id)
        session.commit()

    upload_folder = cast("str", current_app.config["UPLOAD_FOLDER"])
    for image_path in image_paths:
        _ = delete_upload_file(image_path, upload_folder)

    close_board_room(
        board_id,
        board_name,
        collaborator_user_ids,
        skip_sid=request.headers.get("X-Socket-ID"),
    )
    return jsonify({"success": True})


def _extract_position_list(raw: object, label: str) -> list[object]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise InvalidRequestError(f"{label} must be a list")
    return raw


def _parse_position_entries(raw: list[object], label: str) -> list[dict[str, object]]:
    parsed: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise InvalidRequestError(f"Each entry in {label} must be an object")
        item_dict = cast("dict[str, object]", item)
        entry_id = parse_int(item_dict.get("id"), "id")
        pos_x = parse_finite_float(item_dict.get("pos_x"), "pos_x")
        pos_y = parse_finite_float(item_dict.get("pos_y"), "pos_y")
        entry: dict[str, object] = {
            "id": entry_id,
            "pos_x": pos_x,
            "pos_y": pos_y,
        }
        if "z_index" in item_dict and item_dict["z_index"] is not None:
            entry["z_index"] = parse_int(item_dict["z_index"], "z_index")
        parsed.append(entry)
    return parsed


@bp.route("/api/boards/<int:board_id>/positions", methods=["PATCH"])
@require_auth
def update_board_positions(board_id: int) -> Response | tuple[Response, int]:
    data = json_body()
    raw_cards = _extract_position_list(data.get("cards"), "cards")
    raw_notes = _extract_position_list(data.get("notes"), "notes")
    raw_symbols = _extract_position_list(data.get("symbols"), "symbols")
    if not raw_cards and not raw_notes and not raw_symbols:
        return jsonify({"error": "Nothing to update"}), 400
    if len(raw_cards) + len(raw_notes) + len(raw_symbols) > MAX_BATCH_POSITION_ITEMS:
        return jsonify(
            {
                "error": (
                    f"Batch position update exceeds maximum of "
                    f"{MAX_BATCH_POSITION_ITEMS} items"
                )
            }
        ), 400

    card_updates = _parse_position_entries(raw_cards, "cards")
    note_updates = _parse_position_entries(raw_notes, "notes")
    symbol_updates = _parse_position_entries(raw_symbols, "symbols")

    with db_session() as session:
        if not boards_service.board_is_accessible(session, board_id, current_user_id()):
            return jsonify({"error": "Board not found"}), 404
        result = boards_service.update_item_positions(
            session, board_id, card_updates, note_updates, symbol_updates
        )
        session.commit()

    if result["cards"] or result["notes"] or result["symbols"]:
        emit_board_event(
            board_id,
            "items:positions",
            {
                "board_id": board_id,
                "cards": result["cards"],
                "notes": result["notes"],
                "symbols": result["symbols"],
            },
        )
    return jsonify(result)


def _parse_optional_client_key(
    item_dict: dict[str, object], seen_keys: set[str]
) -> str | None:
    if "client_key" not in item_dict or item_dict["client_key"] is None:
        return None
    key = require_str(item_dict, "client_key", max_length=128)
    if key in seen_keys:
        raise InvalidRequestError(f"Duplicate client_key: {key}")
    seen_keys.add(key)
    return key


def _parse_paste_card(
    raw: object, seen_keys: set[str], card_keys: set[str]
) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise InvalidRequestError("Each entry in cards must be an object")
    item = cast("dict[str, object]", raw)
    client_key = _parse_optional_client_key(item, seen_keys)
    title = optional_str(
        item,
        "title",
        strip=True,
        allow_none=True,
        empty_to_none=True,
        max_length=CARD_TITLE_MAX_LEN,
        too_long_message=f"Title must be at most {CARD_TITLE_MAX_LEN} characters",
    )
    description = optional_str(
        item,
        "description",
        strip=True,
        empty_to_none=True,
        max_length=CARD_DESCRIPTION_MAX_LEN,
        too_long_message=(
            f"Description must be at most {CARD_DESCRIPTION_MAX_LEN} characters"
        ),
    )
    pos_x = parse_finite_float(item.get("pos_x"), "pos_x")
    pos_y = parse_finite_float(item.get("pos_y"), "pos_y")
    pin_position = (
        validate_pin_position(item["pin_position"])
        if "pin_position" in item and item["pin_position"] is not None
        else "center"
    )
    inactive = (
        parse_bool(item["inactive"], "inactive")
        if "inactive" in item and item["inactive"] is not None
        else False
    )
    color = validate_card_color(item.get("color"))
    width = (
        validate_dimension(
            item["width"],
            "width",
            min_value=CARD_MIN_WIDTH,
            max_value=CARD_MAX_WIDTH,
        )
        if "width" in item
        else None
    )
    height = (
        validate_dimension(
            item["height"],
            "height",
            min_value=CARD_MIN_HEIGHT,
            max_value=CARD_MAX_HEIGHT,
        )
        if "height" in item
        else None
    )
    source_card_id: int | None = None
    if "source_card_id" in item and item["source_card_id"] is not None:
        source_card_id = parse_int(item["source_card_id"], "source_card_id")
        if source_card_id <= 0:
            raise InvalidRequestError("source_card_id must be a positive integer")
    if title is None and source_card_id is None:
        raise InvalidRequestError("Title is required")
    z_index = (
        parse_int(item["z_index"], "z_index")
        if "z_index" in item and item["z_index"] is not None
        else 0
    )
    if client_key is not None:
        card_keys.add(client_key)
    return {
        "client_key": client_key,
        "title": title,
        "description": description,
        "pos_x": pos_x,
        "pos_y": pos_y,
        "pin_position": pin_position,
        "inactive": inactive,
        "color": color,
        "width": width,
        "height": height,
        "source_card_id": source_card_id,
        "z_index": z_index,
    }


def _parse_paste_note(raw: object, seen_keys: set[str]) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise InvalidRequestError("Each entry in notes must be an object")
    item = cast("dict[str, object]", raw)
    client_key = _parse_optional_client_key(item, seen_keys)
    content = (
        optional_str(
            item,
            "content",
            default="",
            strip=False,
            allow_none=True,
            max_length=NOTE_CONTENT_MAX_LEN,
            too_long_message=(
                f"Note content must be at most {NOTE_CONTENT_MAX_LEN} characters"
            ),
        )
        or ""
    )
    pos_x = parse_finite_float(item.get("pos_x"), "pos_x")
    pos_y = parse_finite_float(item.get("pos_y"), "pos_y")
    width = (
        validate_dimension(
            item["width"],
            "width",
            min_value=NOTE_MIN_WIDTH,
            max_value=NOTE_MAX_WIDTH,
        )
        if "width" in item
        else None
    )
    height = (
        validate_dimension(
            item["height"],
            "height",
            min_value=NOTE_MIN_HEIGHT,
            max_value=NOTE_MAX_HEIGHT,
        )
        if "height" in item
        else None
    )
    z_index = (
        parse_int(item["z_index"], "z_index")
        if "z_index" in item and item["z_index"] is not None
        else 0
    )
    return {
        "client_key": client_key,
        "content": content,
        "pos_x": pos_x,
        "pos_y": pos_y,
        "width": width,
        "height": height,
        "z_index": z_index,
    }


def _parse_paste_symbol(raw: object, seen_keys: set[str]) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise InvalidRequestError("Each entry in symbols must be an object")
    item = cast("dict[str, object]", raw)
    client_key = _parse_optional_client_key(item, seen_keys)
    symbol_type = validate_symbol_type(item.get("symbol_type"))
    color = (
        DEFAULT_SYMBOL_COLOR
        if ("color" not in item or item["color"] is None)
        else validate_symbol_color(item["color"])
    )
    pos_x = parse_finite_float(item.get("pos_x"), "pos_x")
    pos_y = parse_finite_float(item.get("pos_y"), "pos_y")
    width = (
        validate_dimension(
            item["width"],
            "width",
            min_value=SYMBOL_MIN_WIDTH,
            max_value=SYMBOL_MAX_WIDTH,
        )
        if "width" in item
        else None
    )
    height = (
        validate_dimension(
            item["height"],
            "height",
            min_value=SYMBOL_MIN_HEIGHT,
            max_value=SYMBOL_MAX_HEIGHT,
        )
        if "height" in item
        else None
    )
    rotation = (
        0.0
        if ("rotation" not in item or item["rotation"] is None)
        else validate_symbol_rotation(item["rotation"])
    )
    z_index = (
        parse_int(item["z_index"], "z_index")
        if "z_index" in item and item["z_index"] is not None
        else 0
    )
    return {
        "client_key": client_key,
        "symbol_type": symbol_type,
        "color": color,
        "pos_x": pos_x,
        "pos_y": pos_y,
        "width": width,
        "height": height,
        "rotation": rotation,
        "z_index": z_index,
    }


def _parse_paste_connection(raw: object, card_keys: set[str]) -> tuple[str, str]:
    if not isinstance(raw, dict):
        raise InvalidRequestError("Each entry in connections must be an object")
    item = cast("dict[str, object]", raw)
    from_key = require_str(item, "from_key", max_length=128)
    to_key = require_str(item, "to_key", max_length=128)
    if from_key == to_key:
        raise InvalidRequestError("Cannot connect a card to itself")
    if from_key not in card_keys or to_key not in card_keys:
        raise InvalidRequestError("Connection references unknown card client_key")
    return from_key, to_key


@bp.route("/api/boards/<int:board_id>/paste", methods=["POST"])
@require_auth
def paste_board_items(board_id: int) -> Response | tuple[Response, int]:
    data = json_body()
    raw_cards = _extract_position_list(data.get("cards"), "cards")
    raw_notes = _extract_position_list(data.get("notes"), "notes")
    raw_symbols = _extract_position_list(data.get("symbols"), "symbols")
    raw_connections = _extract_position_list(data.get("connections"), "connections")

    if not raw_cards and not raw_notes and not raw_symbols:
        return jsonify({"error": "Nothing to paste"}), 400
    if len(raw_cards) + len(raw_notes) + len(raw_symbols) > MAX_PASTE_ITEMS:
        return jsonify(
            {"error": f"Paste exceeds maximum of {MAX_PASTE_ITEMS} items"}
        ), 400
    if len(raw_connections) > MAX_PASTE_CONNECTIONS:
        return jsonify(
            {
                "error": (
                    f"Paste exceeds maximum of {MAX_PASTE_CONNECTIONS} connections"
                )
            }
        ), 400

    seen_keys: set[str] = set()
    card_keys: set[str] = set()
    cards_spec = [_parse_paste_card(entry, seen_keys, card_keys) for entry in raw_cards]
    notes_spec = [_parse_paste_note(entry, seen_keys) for entry in raw_notes]
    symbols_spec = [_parse_paste_symbol(entry, seen_keys) for entry in raw_symbols]
    connections_spec = [
        _parse_paste_connection(entry, card_keys) for entry in raw_connections
    ]

    upload_folder = cast("str", current_app.config["UPLOAD_FOLDER"])
    max_cards = cast("int", current_app.config["MAX_CARDS_PER_BOARD"])
    max_notes = cast("int", current_app.config["MAX_NOTES_PER_BOARD"])
    max_symbols = cast("int", current_app.config["MAX_SYMBOLS_PER_BOARD"])
    user_id = current_user_id()

    created_image_paths: list[str] = []
    try:
        with db_session() as session:
            if not boards_service.board_is_accessible(session, board_id, user_id):
                return jsonify({"error": "Board not found"}), 404
            result, created_image_paths = paste_service.paste_board_items(
                session,
                board_id,
                user_id,
                cards_spec,
                notes_spec,
                symbols_spec,
                connections_spec,
                upload_folder=upload_folder,
                max_cards=max_cards,
                max_notes=max_notes,
                max_symbols=max_symbols,
            )
            session.commit()
    except Exception:
        for path in created_image_paths:
            _ = delete_upload_file(path, upload_folder)
        raise

    emit_board_event(
        board_id,
        "items:pasted",
        {
            "board_id": board_id,
            "cards": result["cards"],
            "notes": result["notes"],
            "symbols": result["symbols"],
            "connections": result["connections"],
        },
    )
    return jsonify(result), 201


@bp.route("/api/boards/<int:board_id>/leave", methods=["POST"])
@require_auth
def leave_board(board_id: int) -> Response | tuple[Response, int]:
    user_id = current_user_id()
    owner_id: int | None = None
    actor_username = ""
    notif: dict[str, object] | None = None
    owner_unread_count = 0
    with db_session() as session:
        if boards_service.board_is_owned(session, board_id, user_id):
            return jsonify({"error": "Board owner cannot leave their own board"}), 400
        removed = collaborators_service.revoke_collaborator(session, board_id, user_id)
        if not removed:
            return jsonify({"error": "You are not a collaborator on this board"}), 404
        board_meta = boards_service.get_board_meta(session, board_id)
        if board_meta is not None:
            board_name, meta_owner_id = board_meta
            if meta_owner_id is not None:
                owner_id = meta_owner_id
                actor_username = (
                    collaborators_service.get_owner_username(session, user_id) or ""
                )
                notif = notifications_service.create_notification(
                    session,
                    user_id=meta_owner_id,
                    type=notifications_service.NOTIFICATION_TYPE_COLLABORATOR_LEFT,
                    board_id=board_id,
                    board_name=board_name,
                    actor_username=actor_username,
                )
        session.commit()
        if owner_id is not None:
            owner_unread_count = notifications_service.count_unread_notifications(
                session, owner_id
            )

    evict_user_from_board(user_id, board_id)
    if owner_id is not None:
        emit_user_event(
            owner_id,
            "collaborator:left",
            {
                "board_id": board_id,
                "user_id": user_id,
                "username": actor_username,
            },
        )
        if notif is not None:
            emit_user_event(
                owner_id,
                "notification:new",
                {"notification": notif, "unread_count": owner_unread_count},
            )
    return jsonify({"success": True})
