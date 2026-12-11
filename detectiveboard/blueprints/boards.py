"""Board API endpoints."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify, request

from detectiveboard.auth import current_user_id, json_body, require_auth
from detectiveboard.config import BOARD_NAME_MAX_LEN, MAX_BATCH_POSITION_ITEMS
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
from detectiveboard.services.uploads import delete_upload_file
from detectiveboard.validation import (
    InvalidRequestError,
    parse_finite_float,
    parse_int,
    require_str,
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
