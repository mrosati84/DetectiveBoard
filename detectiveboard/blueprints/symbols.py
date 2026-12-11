"""Symbol API endpoints."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify

from detectiveboard.auth import current_user_id, json_body, require_auth
from detectiveboard.config import (
    DEFAULT_SYMBOL_COLOR,
    SYMBOL_MAX_HEIGHT,
    SYMBOL_MAX_WIDTH,
    SYMBOL_MIN_HEIGHT,
    SYMBOL_MIN_WIDTH,
)
from detectiveboard.database import db_session
from detectiveboard.realtime import emit_board_event
from detectiveboard.services import boards as boards_service
from detectiveboard.services import symbols as symbols_service
from detectiveboard.validation import (
    optional_finite_float,
    parse_finite_float,
    parse_int,
    validate_dimension,
    validate_symbol_color,
    validate_symbol_rotation,
    validate_symbol_type,
)

bp = Blueprint("symbols", __name__)


@bp.route("/api/boards/<int:board_id>/symbols", methods=["POST"])
@require_auth
def create_symbol(board_id: int) -> Response | tuple[Response, int]:
    max_symbols = cast("int", current_app.config["MAX_SYMBOLS_PER_BOARD"])
    with db_session() as session:
        if not boards_service.board_is_accessible(session, board_id, current_user_id()):
            return jsonify({"error": "Board not found"}), 404

        data = json_body()
        symbol_type = validate_symbol_type(data.get("symbol_type"))
        color = (
            DEFAULT_SYMBOL_COLOR
            if ("color" not in data or data["color"] is None)
            else validate_symbol_color(data["color"])
        )
        pos_x = optional_finite_float(data, "pos_x", default=100.0, allow_str=True)
        pos_y = optional_finite_float(data, "pos_y", default=100.0, allow_str=True)
        width = (
            validate_dimension(
                data["width"],
                "width",
                min_value=SYMBOL_MIN_WIDTH,
                max_value=SYMBOL_MAX_WIDTH,
            )
            if "width" in data
            else None
        )
        height = (
            validate_dimension(
                data["height"],
                "height",
                min_value=SYMBOL_MIN_HEIGHT,
                max_value=SYMBOL_MAX_HEIGHT,
            )
            if "height" in data
            else None
        )
        rotation = (
            0.0
            if ("rotation" not in data or data["rotation"] is None)
            else validate_symbol_rotation(data["rotation"])
        )
        symbol = symbols_service.create_symbol(
            session,
            board_id,
            symbol_type,
            color,
            pos_x,
            pos_y,
            width=width,
            height=height,
            rotation=rotation,
            max_symbols=max_symbols,
        )
        session.commit()
    emit_board_event(
        board_id, "symbol:created", {"board_id": board_id, "symbol": symbol}
    )
    return jsonify(symbol), 201


@bp.route("/api/symbols/<int:symbol_id>", methods=["PUT", "PATCH"])
@require_auth
def update_symbol(symbol_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        if not symbols_service.symbol_is_accessible(
            session, symbol_id, current_user_id()
        ):
            return jsonify({"error": "Symbol not found"}), 404

        data = json_body()
        updates: dict[str, object] = {}
        if "symbol_type" in data:
            updates["symbol_type"] = validate_symbol_type(data["symbol_type"])
        if "color" in data:
            updates["color"] = validate_symbol_color(data["color"])
        if "pos_x" in data:
            updates["pos_x"] = parse_finite_float(data["pos_x"], "pos_x")
        if "pos_y" in data:
            updates["pos_y"] = parse_finite_float(data["pos_y"], "pos_y")
        if "width" in data:
            updates["width"] = validate_dimension(
                data["width"],
                "width",
                min_value=SYMBOL_MIN_WIDTH,
                max_value=SYMBOL_MAX_WIDTH,
            )
        if "height" in data:
            updates["height"] = validate_dimension(
                data["height"],
                "height",
                min_value=SYMBOL_MIN_HEIGHT,
                max_value=SYMBOL_MAX_HEIGHT,
            )
        if "rotation" in data:
            updates["rotation"] = validate_symbol_rotation(data["rotation"])
        if "z_index" in data:
            updates["z_index"] = parse_int(data["z_index"], "z_index")
        if not updates:
            return jsonify({"error": "Nothing to update"}), 400
        board_id = symbols_service.get_symbol_board_id(session, symbol_id)
        symbol = symbols_service.update_symbol(session, symbol_id, updates)
        session.commit()
    if board_id is not None:
        emit_board_event(
            board_id, "symbol:updated", {"board_id": board_id, "symbol": symbol}
        )
    return jsonify(symbol)


@bp.route("/api/symbols/<int:symbol_id>", methods=["DELETE"])
@require_auth
def delete_symbol(symbol_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        if not symbols_service.symbol_is_accessible(
            session, symbol_id, current_user_id()
        ):
            return jsonify({"error": "Symbol not found"}), 404
        board_id = symbols_service.get_symbol_board_id(session, symbol_id)
        symbols_service.delete_symbol(session, symbol_id)
        session.commit()
    if board_id is not None:
        emit_board_event(
            board_id,
            "symbol:deleted",
            {"board_id": board_id, "symbol_id": symbol_id},
        )
    return jsonify({"success": True})
