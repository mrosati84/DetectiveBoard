"""Board collaborator management API endpoints (owner-only)."""

from typing import cast

from flask import Blueprint, Response, jsonify, request

from detectiveboard.auth import current_user_id, require_auth
from detectiveboard.database import db_session
from detectiveboard.realtime import emit_user_event, evict_user_from_board
from detectiveboard.services import boards as boards_service
from detectiveboard.services import collaborators as collaborators_service
from detectiveboard.services import notifications as notifications_service

bp = Blueprint("collaborators", __name__)


def _parse_usernames(payload: dict[str, object]) -> tuple[list[str] | None, str | None]:
    """Normalize and deduplicate usernames from request JSON.

    Accepts ``{"usernames": ["alice", "bob"]}`` or a single string
    ``{"usernames": "alice, bob"}`` (or ``{"username": "alice"}``).
    """
    raw: object = payload.get("usernames")
    if raw is None and "username" in payload:
        raw = payload.get("username")

    items: list[str] = []
    if isinstance(raw, str):
        items = raw.split(",")
    elif isinstance(raw, list):
        for entry in cast("list[object]", raw):
            if not isinstance(entry, str):
                return None, "Usernames must be strings"
            items.extend(entry.split(","))
    else:
        return None, "At least one username is required"

    normalized: list[str] = []
    seen: set[str] = set()
    for item in items:
        clean = item.strip().lower()
        if clean and clean not in seen:
            seen.add(clean)
            normalized.append(clean)

    if not normalized:
        return None, "At least one username is required"

    return normalized, None


@bp.route("/api/boards/<int:board_id>/collaborators", methods=["GET"])
@require_auth
def list_board_collaborators(board_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        if not boards_service.board_is_owned(session, board_id, current_user_id()):
            return jsonify({"error": "Board not found"}), 404
        collaborators = collaborators_service.list_collaborators(session, board_id)
    return jsonify({"collaborators": collaborators})


@bp.route("/api/boards/<int:board_id>/collaborators", methods=["POST"])
@require_auth
def add_board_collaborators(board_id: int) -> Response | tuple[Response, int]:
    payload = cast("object", request.get_json(silent=True))
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON body"}), 400

    usernames, err = _parse_usernames(cast("dict[str, object]", payload))
    if err is not None or usernames is None:
        return jsonify({"error": err or "At least one username is required"}), 400

    owner_id = current_user_id()
    with db_session() as session:
        if not boards_service.board_is_owned(session, board_id, owner_id):
            return jsonify({"error": "Board not found"}), 404

        owner_username = collaborators_service.get_owner_username(session, owner_id)
        if owner_username is not None and owner_username in usernames:
            return jsonify({"error": "You cannot add yourself as a collaborator"}), 400

        resolved = collaborators_service.resolve_users_by_usernames(session, usernames)
        missing = [u for u in usernames if u not in resolved]
        if missing:
            if len(missing) == 1:
                msg = f"User not found: {missing[0]}"
            else:
                msg = f"Users not found: {', '.join(missing)}"
            return jsonify({"error": msg, "missing": missing}), 404

        ordered_resolved = {u: resolved[u] for u in usernames}
        added = collaborators_service.add_collaborators(
            session, board_id, ordered_resolved
        )
        added_user_ids: list[int] = []
        board_name = ""
        notif_by_user: dict[int, dict[str, object]] = {}
        unread_by_user: dict[int, int] = {}
        if added:
            board_meta = boards_service.get_board_meta(session, board_id)
            board_name = board_meta[0] if board_meta is not None else ""
            added_user_ids = [ordered_resolved[u] for u in added]
            notif_by_user = notifications_service.create_notifications_by_user(
                session,
                user_ids=added_user_ids,
                type=notifications_service.NOTIFICATION_TYPE_BOARD_SHARED,
                board_id=board_id,
                board_name=board_name,
                actor_username=owner_username or "",
            )
        session.commit()
        if added_user_ids:
            unread_by_user = (
                notifications_service.count_unread_notifications_for_users(
                    session, added_user_ids
                )
            )
        collaborators = collaborators_service.list_collaborators(session, board_id)

    for target_user_id in added_user_ids:
        notif = notif_by_user.get(target_user_id)
        if notif is not None:
            emit_user_event(
                target_user_id,
                "notification:new",
                {
                    "notification": notif,
                    "unread_count": unread_by_user.get(target_user_id, 0),
                },
            )
        emit_user_event(
            target_user_id,
            "board:shared",
            {
                "board_id": board_id,
                "board_name": board_name,
                "owner_username": owner_username or "",
            },
        )

    status = 201 if added else 200
    return jsonify({"collaborators": collaborators, "added": added}), status


@bp.route(
    "/api/boards/<int:board_id>/collaborators/<int:user_id>", methods=["DELETE"]
)
@require_auth
def revoke_board_collaborator(
    board_id: int, user_id: int
) -> Response | tuple[Response, int]:
    owner_id = current_user_id()
    with db_session() as session:
        if not boards_service.board_is_owned(session, board_id, owner_id):
            return jsonify({"error": "Board not found"}), 404
        removed = collaborators_service.revoke_collaborator(session, board_id, user_id)
        if not removed:
            return jsonify({"error": "Collaborator not found"}), 404
        board_meta = boards_service.get_board_meta(session, board_id)
        board_name = board_meta[0] if board_meta is not None else ""
        owner_username = collaborators_service.get_owner_username(session, owner_id)
        notif = notifications_service.create_notification(
            session,
            user_id=user_id,
            type=notifications_service.NOTIFICATION_TYPE_ACCESS_REVOKED,
            board_id=board_id,
            board_name=board_name,
            actor_username=owner_username or "",
        )
        session.commit()
        unread_count = notifications_service.count_unread_notifications(
            session, user_id
        )
        collaborators = collaborators_service.list_collaborators(session, board_id)

    evict_user_from_board(user_id, board_id)
    emit_user_event(
        user_id,
        "board:revoked",
        {"board_id": board_id, "board_name": board_name},
    )
    emit_user_event(
        user_id,
        "notification:new",
        {"notification": notif, "unread_count": unread_count},
    )
    return jsonify({"collaborators": collaborators, "removed": [user_id]})


@bp.route("/api/boards/<int:board_id>/collaborators", methods=["DELETE"])
@require_auth
def revoke_board_collaborators_bulk(
    board_id: int,
) -> Response | tuple[Response, int]:
    payload = cast("object", request.get_json(silent=True))
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON body"}), 400

    raw_ids: object = cast("dict[str, object]", payload).get("user_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({"error": "At least one user_id is required"}), 400

    user_ids: list[int] = []
    seen: set[int] = set()
    for entry in cast("list[object]", raw_ids):
        if isinstance(entry, bool) or not isinstance(entry, int):
            return jsonify({"error": "user_ids must be integers"}), 400
        if entry not in seen:
            seen.add(entry)
            user_ids.append(entry)

    owner_id = current_user_id()
    with db_session() as session:
        if not boards_service.board_is_owned(session, board_id, owner_id):
            return jsonify({"error": "Board not found"}), 404
        removed = collaborators_service.revoke_collaborators(
            session, board_id, user_ids
        )
        board_name = ""
        notif_by_user: dict[int, dict[str, object]] = {}
        unread_by_user: dict[int, int] = {}
        if removed:
            board_meta = boards_service.get_board_meta(session, board_id)
            board_name = board_meta[0] if board_meta is not None else ""
            owner_username = collaborators_service.get_owner_username(session, owner_id)
            notif_by_user = notifications_service.create_notifications_by_user(
                session,
                user_ids=removed,
                type=notifications_service.NOTIFICATION_TYPE_ACCESS_REVOKED,
                board_id=board_id,
                board_name=board_name,
                actor_username=owner_username or "",
            )
        session.commit()
        if removed:
            unread_by_user = (
                notifications_service.count_unread_notifications_for_users(
                    session, removed
                )
            )
        collaborators = collaborators_service.list_collaborators(session, board_id)

    for target_user_id in removed:
        evict_user_from_board(target_user_id, board_id)
        emit_user_event(
            target_user_id,
            "board:revoked",
            {"board_id": board_id, "board_name": board_name},
        )
        notif = notif_by_user.get(target_user_id)
        if notif is not None:
            emit_user_event(
                target_user_id,
                "notification:new",
                {
                    "notification": notif,
                    "unread_count": unread_by_user.get(target_user_id, 0),
                },
            )
    return jsonify({"collaborators": collaborators, "removed": removed})
