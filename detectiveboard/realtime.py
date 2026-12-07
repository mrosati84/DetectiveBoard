"""Real-time WebSocket event handlers and room broadcast helpers.

Manages authenticated Socket.IO client sessions, board room membership,
ephemeral drag broadcasts, and post-commit board mutation broadcasts from
REST endpoints.
"""

from dataclasses import dataclass
import math
from typing import cast

import jwt as pyjwt
from flask import has_request_context, request
from flask_socketio import join_room, leave_room

from detectiveboard.auth import decode_token
from detectiveboard.database import db_session
from detectiveboard.db import user_can_access_board
from detectiveboard.extensions import socketio
from detectiveboard.services import accounts


@dataclass
class ClientSession:
    """In-memory state associated with an authenticated Socket.IO sid."""

    sid: str
    user_id: int
    username: str
    board_id: int | None = None


_sessions: dict[str, ClientSession] = {}
_handlers_registered = False

CURSOR_PALETTE: tuple[str, ...] = (
    "#e11d48",  # vivid crimson
    "#2563eb",  # royal blue
    "#059669",  # emerald
    "#d97706",  # deep amber
    "#7c3aed",  # vivid violet
    "#0891b2",  # rich teal
    "#db2777",  # magenta
    "#ea580c",  # burnt orange
)


def user_color(user_id: int) -> str:
    """Return a deterministic high-contrast color for a user ID."""
    return CURSOR_PALETTE[abs(user_id) % len(CURSOR_PALETTE)]


def board_room(board_id: int) -> str:
    return f"board:{board_id}"


def user_room(user_id: int) -> str:
    return f"user:{user_id}"


def get_session(sid: str) -> ClientSession | None:
    return _sessions.get(sid)


def get_board_sessions(board_id: int) -> list[ClientSession]:
    return [s for s in _sessions.values() if s.board_id == board_id]


def get_board_presence(board_id: int) -> list[dict[str, object]]:
    """Return deduplicated online users on ``board_id``, sorted by user_id."""
    by_user: dict[int, ClientSession] = {}
    for sess in _sessions.values():
        if sess.board_id == board_id and sess.user_id not in by_user:
            by_user[sess.user_id] = sess
    return [
        {
            "user_id": uid,
            "username": by_user[uid].username,
            "color": user_color(uid),
        }
        for uid in sorted(by_user)
    ]


def _user_has_session_on_board(user_id: int, board_id: int) -> bool:
    return any(
        s.user_id == user_id and s.board_id == board_id
        for s in _sessions.values()
    )


def emit_presence_update(board_id: int) -> None:
    """Broadcast the deduplicated online presence list for ``board_id``."""
    socketio.emit(
        "presence:update",
        {"board_id": board_id, "users": get_board_presence(board_id)},
        to=board_room(board_id),
    )


def _emit_cursor_remove_if_gone(board_id: int, user_id: int) -> None:
    """Emit ``cursor:remove`` if ``user_id`` has no remaining tabs on ``board_id``."""
    if not _user_has_session_on_board(user_id, board_id):
        socketio.emit(
            "cursor:remove",
            {"board_id": board_id, "user_id": user_id},
            to=board_room(board_id),
        )


def get_user_sids(user_id: int) -> list[str]:
    return [sid for sid, s in _sessions.items() if s.user_id == user_id]


def clear_sessions() -> None:
    """Clear the in-memory session registry (used in tests)."""
    _sessions.clear()


def _current_sid() -> str:
    return cast("str", getattr(request, "sid", ""))


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    if not math.isfinite(val):
        return None
    return val


def emit_board_event(
    board_id: int,
    event: str,
    payload: dict[str, object],
) -> None:
    """Broadcast a board mutation event to all clients in ``board:<board_id>``.

    Reads the optional ``X-Socket-ID`` header from the active HTTP request and
    passes ``skip_sid`` so the originating client does not receive an echo of
    its own REST mutation.
    """
    actor_sid: str | None = None
    if has_request_context():
        raw_sid = (request.headers.get("X-Socket-ID") or "").strip()
        if raw_sid:
            actor_sid = raw_sid

    if actor_sid:
        socketio.emit(event, payload, to=board_room(board_id), skip_sid=actor_sid)
    else:
        socketio.emit(event, payload, to=board_room(board_id))


def emit_user_event(
    user_id: int,
    event: str,
    payload: dict[str, object],
) -> None:
    """Emit a real-time event to a user's personal room ``user:<user_id>``."""
    socketio.emit(event, payload, to=user_room(user_id))


def evict_user_from_board(user_id: int, board_id: int) -> bool:
    """Forcefully remove all active tabs of ``user_id`` from ``board:<board_id>``.

    Clears each matching session's ``board_id``, removes the sid from the
    Socket.IO room so no further board broadcasts reach them, and notifies
    remaining room members via ``presence:update`` and ``cursor:remove``.
    """
    room = board_room(board_id)
    evicted = False
    for sess in list(_sessions.values()):
        if sess.user_id == user_id and sess.board_id == board_id:
            socketio.server.leave_room(sess.sid, room, namespace="/")
            sess.board_id = None
            evicted = True

    if evicted:
        emit_presence_update(board_id)
        socketio.emit(
            "cursor:remove",
            {"board_id": board_id, "user_id": user_id},
            to=room,
        )
    return evicted


def close_board_room(
    board_id: int,
    board_name: str,
    collaborator_user_ids: list[int],
    skip_sid: str | None = None,
) -> None:
    """Broadcast ``board:deleted`` and evict all active sessions from ``board:<board_id>``."""
    room = board_room(board_id)
    payload: dict[str, object] = {
        "board_id": board_id,
        "board_name": board_name,
    }
    clean_skip = skip_sid.strip() if isinstance(skip_sid, str) and skip_sid.strip() else None
    if clean_skip:
        socketio.emit("board:deleted", payload, to=room, skip_sid=clean_skip)
    else:
        socketio.emit("board:deleted", payload, to=room)

    seen_users: set[int] = set()
    for collab_id in collaborator_user_ids:
        if collab_id not in seen_users:
            seen_users.add(collab_id)
            emit_user_event(collab_id, "board:deleted", payload)

    for sess in list(get_board_sessions(board_id)):
        socketio.server.leave_room(sess.sid, room, namespace="/")
        sess.board_id = None


def register_realtime_handlers() -> None:
    """Register Socket.IO event handlers once per process."""
    global _handlers_registered
    if _handlers_registered:
        return
    _handlers_registered = True

    @socketio.on("connect")
    def handle_connect(auth: object = None) -> bool:
        token: str | None = None
        if isinstance(auth, dict):
            raw = auth.get("token")
            if isinstance(raw, str) and raw.strip():
                token = raw.strip()
        if not token:
            raw_qs = request.args.get("token", "")
            if isinstance(raw_qs, str) and raw_qs.strip():
                token = raw_qs.strip()
        if not token:
            return False

        try:
            payload = decode_token(token)
            raw_uid = payload.get("user_id")
            user_id = _as_int(raw_uid)
            if user_id is None:
                return False
        except pyjwt.InvalidTokenError:
            return False

        with db_session() as session:
            user = accounts.get_user_by_id(session, user_id)
        if not user:
            return False

        sid = _current_sid()
        username = cast("str", user["email"])
        _sessions[sid] = ClientSession(
            sid=sid,
            user_id=user_id,
            username=username,
            board_id=None,
        )
        join_room(user_room(user_id))
        return True

    @socketio.on("disconnect")
    def handle_disconnect() -> None:
        sid = _current_sid()
        client = _sessions.pop(sid, None)
        if client is not None and client.board_id is not None:
            old_board_id = client.board_id
            leave_room(board_room(old_board_id))
            emit_presence_update(old_board_id)
            _emit_cursor_remove_if_gone(old_board_id, client.user_id)

    @socketio.on("board:join")
    def handle_board_join(data: object = None) -> dict[str, object]:
        sid = _current_sid()
        client = _sessions.get(sid)
        if client is None:
            return {"ok": False, "error": "Unauthorized"}

        board_id = _as_int(data.get("board_id")) if isinstance(data, dict) else None
        if board_id is None:
            return {"ok": False, "error": "Invalid board_id"}

        with db_session() as session:
            allowed = user_can_access_board(session, board_id, client.user_id)
        if not allowed:
            return {"ok": False, "error": "Forbidden"}

        old_board_id = client.board_id
        if old_board_id is not None and old_board_id != board_id:
            leave_room(board_room(old_board_id))

        join_room(board_room(board_id))
        client.board_id = board_id

        if old_board_id is not None and old_board_id != board_id:
            emit_presence_update(old_board_id)
            _emit_cursor_remove_if_gone(old_board_id, client.user_id)

        emit_presence_update(board_id)
        return {"ok": True, "board_id": board_id}

    @socketio.on("board:leave")
    def handle_board_leave(data: object = None) -> dict[str, object]:
        sid = _current_sid()
        client = _sessions.get(sid)
        if client is None:
            return {"ok": False, "error": "Unauthorized"}

        requested_id = (
            _as_int(data.get("board_id")) if isinstance(data, dict) else None
        )
        target_id = requested_id if requested_id is not None else client.board_id
        if target_id is not None:
            was_on_board = client.board_id == target_id
            leave_room(board_room(target_id))
            if was_on_board:
                client.board_id = None
                emit_presence_update(target_id)
                _emit_cursor_remove_if_gone(target_id, client.user_id)
        return {"ok": True}

    @socketio.on("cursor:move")
    def handle_cursor_move(data: object = None) -> None:
        if not isinstance(data, dict):
            return
        sid = _current_sid()
        client = _sessions.get(sid)
        if client is None:
            return

        board_id = _as_int(data.get("board_id"))
        x = _as_float(data.get("x"))
        y = _as_float(data.get("y"))
        if (
            board_id is None
            or x is None
            or y is None
            or client.board_id != board_id
        ):
            return

        socketio.emit(
            "cursor:move",
            {
                "board_id": board_id,
                "user_id": client.user_id,
                "username": client.username,
                "color": user_color(client.user_id),
                "x": x,
                "y": y,
            },
            to=board_room(board_id),
            skip_sid=sid,
        )

    @socketio.on("card:drag")
    def handle_card_drag(data: object = None) -> None:
        if not isinstance(data, dict):
            return
        sid = _current_sid()
        client = _sessions.get(sid)
        if client is None:
            return

        board_id = _as_int(data.get("board_id"))
        card_id = _as_int(data.get("card_id"))
        pos_x = _as_float(data.get("pos_x"))
        pos_y = _as_float(data.get("pos_y"))
        if (
            board_id is None
            or card_id is None
            or pos_x is None
            or pos_y is None
            or client.board_id != board_id
        ):
            return

        z_index = _as_int(data.get("z_index"))
        payload: dict[str, object] = {
            "board_id": board_id,
            "card_id": card_id,
            "pos_x": pos_x,
            "pos_y": pos_y,
            "user_id": client.user_id,
        }
        if z_index is not None:
            payload["z_index"] = z_index

        socketio.emit(
            "card:drag",
            payload,
            to=board_room(board_id),
            skip_sid=sid,
        )

    @socketio.on("note:drag")
    def handle_note_drag(data: object = None) -> None:
        if not isinstance(data, dict):
            return
        sid = _current_sid()
        client = _sessions.get(sid)
        if client is None:
            return

        board_id = _as_int(data.get("board_id"))
        note_id = _as_int(data.get("note_id"))
        pos_x = _as_float(data.get("pos_x"))
        pos_y = _as_float(data.get("pos_y"))
        if (
            board_id is None
            or note_id is None
            or pos_x is None
            or pos_y is None
            or client.board_id != board_id
        ):
            return

        z_index = _as_int(data.get("z_index"))
        payload: dict[str, object] = {
            "board_id": board_id,
            "note_id": note_id,
            "pos_x": pos_x,
            "pos_y": pos_y,
            "user_id": client.user_id,
        }
        if z_index is not None:
            payload["z_index"] = z_index

        socketio.emit(
            "note:drag",
            payload,
            to=board_room(board_id),
            skip_sid=sid,
        )

    @socketio.on("items:drag")
    def handle_items_drag(data: object = None) -> None:
        if not isinstance(data, dict):
            return
        sid = _current_sid()
        client = _sessions.get(sid)
        if client is None:
            return

        board_id = _as_int(data.get("board_id"))
        if board_id is None or client.board_id != board_id:
            return

        def _sanitize_items(raw_list: object) -> list[dict[str, object]]:
            if not isinstance(raw_list, list):
                return []
            cleaned: list[dict[str, object]] = []
            for entry in raw_list:
                if not isinstance(entry, dict):
                    continue
                item_id = _as_int(entry.get("id"))
                pos_x = _as_float(entry.get("pos_x"))
                pos_y = _as_float(entry.get("pos_y"))
                if item_id is None or pos_x is None or pos_y is None:
                    continue
                item_payload: dict[str, object] = {
                    "id": item_id,
                    "pos_x": pos_x,
                    "pos_y": pos_y,
                }
                z_index = _as_int(entry.get("z_index"))
                if z_index is not None:
                    item_payload["z_index"] = z_index
                cleaned.append(item_payload)
            return cleaned

        cards_payload = _sanitize_items(data.get("cards"))
        notes_payload = _sanitize_items(data.get("notes"))
        if not cards_payload and not notes_payload:
            return

        socketio.emit(
            "items:drag",
            {
                "board_id": board_id,
                "cards": cards_payload,
                "notes": notes_payload,
                "user_id": client.user_id,
            },
            to=board_room(board_id),
            skip_sid=sid,
        )
