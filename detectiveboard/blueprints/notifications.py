"""In-app notifications API endpoints."""

from flask import Blueprint, Response, jsonify

from detectiveboard.auth import current_user_id, require_auth
from detectiveboard.database import db_session
from detectiveboard.services import notifications as notifications_service

bp = Blueprint("notifications", __name__)


@bp.route("/api/notifications", methods=["GET"])
@require_auth
def get_notifications() -> Response:
    with db_session() as session:
        notifications, unread_count = notifications_service.list_notifications(
            session, current_user_id()
        )
    return jsonify({"notifications": notifications, "unread_count": unread_count})


@bp.route("/api/notifications/<int:notification_id>/read", methods=["PATCH"])
@require_auth
def read_notification(notification_id: int) -> Response | tuple[Response, int]:
    with db_session() as session:
        notification = notifications_service.mark_notification_read(
            session, notification_id, current_user_id()
        )
        if notification is None:
            return jsonify({"error": "Notification not found"}), 404
        session.commit()
    return jsonify({"notification": notification})


@bp.route("/api/notifications/read-all", methods=["POST"])
@require_auth
def read_all_notifications() -> Response:
    with db_session() as session:
        updated = notifications_service.mark_all_notifications_read(
            session, current_user_id()
        )
        session.commit()
    return jsonify({"success": True, "updated": updated})
