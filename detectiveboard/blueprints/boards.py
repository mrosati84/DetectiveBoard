"""Board API endpoints."""

import math
from typing import cast

from flask import Blueprint, Response, jsonify, request

from detectiveboard.auth import current_user_id, json_body, require_auth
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
    name = cast("str", data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Name is required"}), 400
    with db_session() as session:
        board = boards_service.create_board(session, current_user_id(), name)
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
    name = cast("str", data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Name is required"}), 400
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
        boards_service.delete_board(session, board_id, user_id)
        session.commit()

    close_board_room(
        board_id,
        board_name,
        collaborator_user_ids,
        skip_sid=request.headers.get("X-Socket-ID"),
    )
    return jsonify({"success": True})


def _parse_position_entries(
    raw: object, label: str
) -> tuple[list[dict[str, object]] | None, str | None]:
    if raw is None:
        return [], None
    if not isinstance(raw, list):
        return None, f"{label} must be a list"
    parsed: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, dict):
            return None, f"Each entry in {label} must be an object"
        raw_id = item.get("id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, int):
            return None, f"Each entry in {label} must have an integer id"
        raw_x = item.get("pos_x")
        raw_y = item.get("pos_y")
        if (
            isinstance(raw_x, bool)
            or not isinstance(raw_x, (int, float))
            or not math.isfinite(float(raw_x))
            or isinstance(raw_y, bool)
            or not isinstance(raw_y, (int, float))
            or not math.isfinite(float(raw_y))
        ):
            return None, f"Each entry in {label} must have finite numeric pos_x and pos_y"
        entry: dict[str, object] = {
            "id": raw_id,
            "pos_x": float(raw_x),
            "pos_y": float(raw_y),
        }
        if "z_index" in item and item["z_index"] is not None:
            raw_z = item["z_index"]
            if isinstance(raw_z, bool) or not isinstance(raw_z, int):
                return None, "z_index must be an integer"
            entry["z_index"] = raw_z
        parsed.append(entry)
    return parsed, None


@bp.route("/api/boards/<int:board_id>/positions", methods=["PATCH"])
@require_auth
def update_board_positions(board_id: int) -> Response | tuple[Response, int]:
    data = json_body()
    card_updates, err = _parse_position_entries(data.get("cards"), "cards")
    if err is not None or card_updates is None:
        return jsonify({"error": err}), 400
    note_updates, err = _parse_position_entries(data.get("notes"), "notes")
    if err is not None or note_updates is None:
        return jsonify({"error": err}), 400
    if not card_updates and not note_updates:
        return jsonify({"error": "Nothing to update"}), 400

    with db_session() as session:
        if not boards_service.board_is_accessible(session, board_id, current_user_id()):
            return jsonify({"error": "Board not found"}), 404
        result = boards_service.update_item_positions(
            session, board_id, card_updates, note_updates
        )
        session.commit()

    if result["cards"] or result["notes"]:
        emit_board_event(
            board_id,
            "items:positions",
            {
                "board_id": board_id,
                "cards": result["cards"],
                "notes": result["notes"],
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
        if board_meta is not None and board_meta[1] is not None:
            board_name, owner_id = board_meta
            actor_username = (
                collaborators_service.get_owner_username(session, user_id) or ""
            )
            notif = notifications_service.create_notification(
                session,
                user_id=owner_id,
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
