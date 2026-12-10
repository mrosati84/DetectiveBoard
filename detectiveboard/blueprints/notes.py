"""Note API endpoints."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify

from detectiveboard.auth import current_user_id, json_body, require_auth
from detectiveboard.config import (
    NOTE_CONTENT_MAX_LEN,
    NOTE_MAX_HEIGHT,
    NOTE_MAX_WIDTH,
    NOTE_MIN_HEIGHT,
    NOTE_MIN_WIDTH,
)
from detectiveboard.database import db_session
from detectiveboard.realtime import emit_board_event
from detectiveboard.services import boards as boards_service
from detectiveboard.services import notes as notes_service
from detectiveboard.validation import (
    optional_finite_float,
    optional_str,
    parse_finite_float,
    parse_int,
    validate_dimension,
)

bp = Blueprint("notes", __name__)


@bp.route("/api/boards/<int:board_id>/notes", methods=["POST"])
@require_auth
def create_note(board_id: int) -> Response | tuple[Response, int]:
    max_notes = cast("int", current_app.config["MAX_NOTES_PER_BOARD"])
    with db_session() as session:
        if not boards_service.board_is_accessible(session, board_id, current_user_id()):
            return jsonify({"error": "Board not found"}), 404

        data = json_body()
        content = (
            optional_str(
                data,
                "content",
                default="",
                strip=True,
                max_length=NOTE_CONTENT_MAX_LEN,
                too_long_message=(
                    f"Note content must be at most {NOTE_CONTENT_MAX_LEN} characters"
                ),
            )
            or ""
        )
        pos_x = optional_finite_float(data, "pos_x", default=200.0, allow_str=True)
        pos_y = optional_finite_float(data, "pos_y", default=150.0, allow_str=True)
        note = notes_service.create_note(
            session, board_id, content, pos_x, pos_y, max_notes=max_notes
        )
        session.commit()
    emit_board_event(board_id, "note:created", {"board_id": board_id, "note": note})
    return jsonify(note), 201


@bp.route("/api/notes/<int:note_id>", methods=["PUT"])
@require_auth
def update_note(note_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        if not notes_service.note_is_accessible(session, note_id, current_user_id()):
            return jsonify({"error": "Note not found"}), 404

        data = json_body()
        updates: dict[str, object] = {}
        if "content" in data:
            updates["content"] = optional_str(
                data,
                "content",
                allow_none=False,
                max_length=NOTE_CONTENT_MAX_LEN,
                too_long_message=(
                    f"Note content must be at most {NOTE_CONTENT_MAX_LEN} characters"
                ),
            )
        if "pos_x" in data:
            updates["pos_x"] = parse_finite_float(data["pos_x"], "pos_x")
        if "pos_y" in data:
            updates["pos_y"] = parse_finite_float(data["pos_y"], "pos_y")
        if "z_index" in data:
            updates["z_index"] = parse_int(data["z_index"], "z_index")
        if "width" in data:
            updates["width"] = validate_dimension(
                data["width"],
                "width",
                min_value=NOTE_MIN_WIDTH,
                max_value=NOTE_MAX_WIDTH,
            )
        if "height" in data:
            updates["height"] = validate_dimension(
                data["height"],
                "height",
                min_value=NOTE_MIN_HEIGHT,
                max_value=NOTE_MAX_HEIGHT,
            )
        if not updates:
            return jsonify({"error": "Niente da aggiornare"}), 400
        board_id = notes_service.get_note_board_id(session, note_id)
        note = notes_service.update_note(session, note_id, updates)
        session.commit()
    if board_id is not None:
        emit_board_event(board_id, "note:updated", {"board_id": board_id, "note": note})
    return jsonify(note)


@bp.route("/api/notes/<int:note_id>", methods=["DELETE"])
@require_auth
def delete_note(note_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        if not notes_service.note_is_accessible(session, note_id, current_user_id()):
            return jsonify({"error": "Note not found"}), 404
        board_id = notes_service.get_note_board_id(session, note_id)
        notes_service.delete_note(session, note_id)
        session.commit()
    if board_id is not None:
        emit_board_event(
            board_id, "note:deleted", {"board_id": board_id, "note_id": note_id}
        )
    return jsonify({"success": True})
