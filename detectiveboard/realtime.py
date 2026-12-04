"""Real-time WebSocket event handlers and room broadcast helpers.

Manages authenticated Socket.IO client sessions, board room membership,
ephemeral drag broadcasts, and post-commit board mutation broadcasts from
REST endpoints.
"""

from dataclasses import dataclass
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


def board_room(board_id: int) -> str:
    return f"board:{board_id}"


def user_room(user_id: int) -> str:
    return f"user:{user_id}"


def get_session(sid: str) -> ClientSession | None:
    return _sessions.get(sid)


def get_board_sessions(board_id: int) -> list[ClientSession]:
    return [s for s in _sessions.values() if s.board_id == board_id]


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
    return float(value)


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
            leave_room(board_room(client.board_id))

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

        if client.board_id is not None and client.board_id != board_id:
            leave_room(board_room(client.board_id))

        join_room(board_room(board_id))
        client.board_id = board_id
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
            leave_room(board_room(target_id))
            if client.board_id == target_id:
                client.board_id = None
        return {"ok": True}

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

        socketio.emit(
            "card:drag",
            {
                "board_id": board_id,
                "card_id": card_id,
                "pos_x": pos_x,
                "pos_y": pos_y,
                "user_id": client.user_id,
            },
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

        socketio.emit(
            "note:drag",
            {
                "board_id": board_id,
                "note_id": note_id,
                "pos_x": pos_x,
                "pos_y": pos_y,
                "user_id": client.user_id,
            },
            to=board_room(board_id),
            skip_sid=sid,
        )
