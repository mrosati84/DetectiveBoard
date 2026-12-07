"""In-app notifications persistence and queries."""

from datetime import datetime
from typing import Any, cast

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from detectiveboard.database import row_to_dict
from detectiveboard.models import Notification

NOTIFICATION_TYPE_BOARD_SHARED = "board_shared"
NOTIFICATION_TYPE_ACCESS_REVOKED = "access_revoked"
NOTIFICATION_TYPE_COLLABORATOR_LEFT = "collaborator_left"
NOTIFICATION_TYPE_UPDATE = "update"
DEFAULT_NOTIFICATION_LIMIT = 30

_NOTIFICATION_RETURNING = (
    Notification.id,
    Notification.user_id,
    Notification.type,
    Notification.board_id,
    Notification.board_name,
    Notification.actor_username,
    Notification.update_slug,
    Notification.is_read,
    Notification.created_at,
)


def _serialize_notification(row_dict: dict[str, object]) -> dict[str, object]:
    created_at = row_dict.get("created_at")
    if isinstance(created_at, datetime):
        created_at_str = created_at.isoformat()
    else:
        created_at_str = str(created_at) if created_at is not None else ""
    notif_type = cast("str", row_dict["type"])
    board_name = cast("str", row_dict["board_name"])
    update_slug = cast("str | None", row_dict.get("update_slug"))
    return {
        "id": cast("int", row_dict["id"]),
        "type": notif_type,
        "board_id": cast("int | None", row_dict["board_id"]),
        "board_name": board_name,
        "actor_username": cast("str", row_dict["actor_username"]),
        "update_slug": update_slug,
        "title": board_name if notif_type == NOTIFICATION_TYPE_UPDATE else None,
        "is_read": bool(row_dict["is_read"]),
        "created_at": created_at_str,
    }


def create_notification(
    session: Session,
    *,
    user_id: int,
    type: str,
    board_id: int | None,
    board_name: str,
    actor_username: str,
    update_slug: str | None = None,
) -> dict[str, object]:
    """Insert a single notification in the current transaction and return it."""
    row = session.execute(
        insert(Notification)
        .values(
            user_id=user_id,
            type=type,
            board_id=board_id,
            board_name=board_name,
            actor_username=actor_username,
            update_slug=update_slug,
        )
        .returning(*_NOTIFICATION_RETURNING)
    ).one()
    return _serialize_notification(row_to_dict(row))


def create_notifications_by_user(
    session: Session,
    *,
    user_ids: list[int],
    type: str,
    board_id: int | None,
    board_name: str,
    actor_username: str,
    update_slug: str | None = None,
) -> dict[int, dict[str, object]]:
    """Insert one notification per recipient and return ``{user_id: notification}``."""
    if not user_ids:
        return {}
    values = [
        {
            "user_id": uid,
            "type": type,
            "board_id": board_id,
            "board_name": board_name,
            "actor_username": actor_username,
            "update_slug": update_slug,
        }
        for uid in user_ids
    ]
    rows = session.execute(
        insert(Notification).values(values).returning(*_NOTIFICATION_RETURNING)
    ).all()
    by_user: dict[int, dict[str, object]] = {}
    for row in rows:
        row_dict = row_to_dict(row)
        uid = cast("int", row_dict["user_id"])
        by_user[uid] = _serialize_notification(row_dict)
    return by_user


def create_notifications_for_users(
    session: Session,
    *,
    user_ids: list[int],
    type: str,
    board_id: int | None,
    board_name: str,
    actor_username: str,
    update_slug: str | None = None,
) -> list[dict[str, object]]:
    """Insert one notification per recipient in the current transaction."""
    by_user = create_notifications_by_user(
        session,
        user_ids=user_ids,
        type=type,
        board_id=board_id,
        board_name=board_name,
        actor_username=actor_username,
        update_slug=update_slug,
    )
    return [by_user[uid] for uid in user_ids if uid in by_user]


def count_unread_notifications(session: Session, user_id: int) -> int:
    """Return the number of unread notifications for ``user_id``."""
    unread_row = session.execute(
        select(func.count(Notification.id)).where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
    ).scalar_one()
    return int(unread_row)


def count_unread_notifications_for_users(
    session: Session, user_ids: list[int]
) -> dict[int, int]:
    """Return ``{user_id: unread_count}`` for all users in ``user_ids``."""
    if not user_ids:
        return {}
    rows = session.execute(
        select(Notification.user_id, func.count(Notification.id))
        .where(
            Notification.user_id.in_(user_ids),
            Notification.is_read.is_(False),
        )
        .group_by(Notification.user_id)
    ).all()
    counts = {uid: 0 for uid in user_ids}
    for row in rows:
        counts[cast("int", row[0])] = int(row[1])
    return counts


def list_notifications(
    session: Session, user_id: int, limit: int = DEFAULT_NOTIFICATION_LIMIT
) -> tuple[list[dict[str, object]], int]:
    """Return ``(latest_notifications, unread_count)`` for ``user_id``."""
    rows = session.execute(
        select(*_NOTIFICATION_RETURNING)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    ).all()
    unread_count = count_unread_notifications(session, user_id)
    notifications = [_serialize_notification(row_to_dict(row)) for row in rows]
    return notifications, unread_count


def mark_notification_read(
    session: Session, notification_id: int, user_id: int
) -> dict[str, object] | None:
    """Mark a single notification as read if it belongs to ``user_id``."""
    row = session.execute(
        update(Notification)
        .where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
        .values(is_read=True)
        .returning(*_NOTIFICATION_RETURNING)
    ).first()
    if row is None:
        return None
    return _serialize_notification(row_to_dict(row))


def mark_all_notifications_read(session: Session, user_id: int) -> int:
    """Mark all unread notifications for ``user_id`` as read and return count."""
    result = cast(
        "CursorResult[Any]",
        session.execute(
            update(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True)
        ),
    )
    return int(result.rowcount or 0)
