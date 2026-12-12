"""Board sharing API endpoints."""

from flask import Blueprint, Response, jsonify

from detectiveboard.auth import current_user_id, require_auth
from detectiveboard.database import db_session
from detectiveboard.demo_boards import get_demo_board_payload
from detectiveboard.services import boards as boards_service
from detectiveboard.services import share as share_service

bp = Blueprint("share", __name__)


@bp.route("/api/boards/<int:board_id>/share", methods=["POST"])
@require_auth
def enable_share(board_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        if not boards_service.board_is_owned(session, board_id, current_user_id()):
            return jsonify({"error": "Board not found"}), 404
        token = share_service.enable_share(session, board_id)
        session.commit()
    return jsonify({"share_token": token, "share_url": f"/share/{token}"})


@bp.route("/api/boards/<int:board_id>/share", methods=["DELETE"])
@require_auth
def disable_share(board_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        if not boards_service.board_is_owned(session, board_id, current_user_id()):
            return jsonify({"error": "Board not found"}), 404
        share_service.disable_share(session, board_id)
        session.commit()
    return jsonify({"ok": True})


@bp.route("/api/share/<token>", methods=["GET"])
def get_shared_board(token: str) -> Response | tuple[Response, int]:
    with db_session() as session:
        payload = share_service.get_shared_board_payload(session, token)
    if payload is None:
        return jsonify({"error": "Board not found"}), 404
    return jsonify(payload)


@bp.route("/api/demo/<slug>", methods=["GET"])
def get_demo_board(slug: str) -> Response | tuple[Response, int]:
    payload = get_demo_board_payload(slug)
    if payload is None:
        return jsonify({"error": "Demo board not found"}), 404
    return jsonify(payload)
