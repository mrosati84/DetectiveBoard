"""Connection (red yarn) API endpoints."""

from typing import TypeGuard

from flask import Blueprint, Response, jsonify, request
from sqlalchemy.exc import IntegrityError

from detectiveboard.auth import current_user_id, require_auth
from detectiveboard.database import db_session
from detectiveboard.realtime import emit_board_event
from detectiveboard.services import cards as cards_service
from detectiveboard.services import connections as connections_service

bp = Blueprint("connections", __name__)


def _is_positive_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _parse_card_ids() -> tuple[tuple[int, int], None] | tuple[None, str]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, "Both card IDs are required"
    raw_id1 = data.get("card_id_1")
    raw_id2 = data.get("card_id_2")
    if raw_id1 is None or raw_id2 is None:
        return None, "Both card IDs are required"
    if not _is_positive_int(raw_id1) or not _is_positive_int(raw_id2):
        return None, "Card IDs must be positive integers"
    return (raw_id1, raw_id2), None


@bp.route("/api/connections", methods=["POST"])
@require_auth
def create_connection() -> Response | tuple[Response, int]:
    pair, error = _parse_card_ids()
    if pair is None:
        return jsonify({"error": error}), 400
    id1, id2 = pair
    if id1 == id2:
        return jsonify({"error": "Cannot connect a card to itself"}), 400
    if id1 > id2:
        id1, id2 = id2, id1

    with db_session() as session:
        if not connections_service.both_cards_accessible(
            session, current_user_id(), id1, id2
        ):
            return jsonify({"error": "Card not found"}), 404

        board_id = connections_service.get_shared_board_id(session, id1, id2)
        if board_id is None:
            return jsonify({"error": "Cards must belong to the same board"}), 400

        try:
            connection = connections_service.create_connection(session, id1, id2)
            session.commit()
        except ValueError as exc:
            session.rollback()
            return jsonify({"error": str(exc)}), 400
        except IntegrityError:
            session.rollback()
            return jsonify({"error": "Connection already exists"}), 409

    emit_board_event(
        board_id,
        "connection:created",
        {"board_id": board_id, "connection": connection},
    )
    return jsonify(connection), 201


@bp.route("/api/connections", methods=["DELETE"])
@require_auth
def delete_connection() -> Response | tuple[Response, int]:
    pair, error = _parse_card_ids()
    if pair is None:
        return jsonify({"error": error}), 400
    id1, id2 = pair
    if id1 > id2:
        id1, id2 = id2, id1

    with db_session() as session:
        if not connections_service.both_cards_accessible(
            session, current_user_id(), id1, id2
        ):
            return jsonify({"error": "Card not found"}), 404

        board_id = cards_service.get_card_board_id(session, id1)
        connection_id = connections_service.delete_connection(session, id1, id2)
        session.commit()
    if board_id is not None and connection_id is not None:
        emit_board_event(
            board_id,
            "connection:deleted",
            {
                "board_id": board_id,
                "connection_id": connection_id,
                "card_id_1": id1,
                "card_id_2": id2,
            },
        )
    return jsonify({"success": True})
