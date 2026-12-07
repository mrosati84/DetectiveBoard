"""Tests for WebSocket infrastructure and real-time board state sync (Slice 4)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt as pyjwt
from flask.testing import FlaskClient

from app import app
from detectiveboard.extensions import socketio
from detectiveboard.realtime import get_board_sessions, get_session, get_user_sids
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _register(client: FlaskClient, username: str) -> tuple[str, int]:
    res = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert res.status_code == 201
    token = extract_auth_cookie(res)
    return token, int(res.get_json()["user"]["id"])


def _headers(token: str, sid: str | None = None) -> dict[str, str]:
    extra = {"X-Socket-ID": sid} if sid else None
    return auth_cookie_header(token, extra)


def _create_board(client: FlaskClient, token: str, name: str = "Case Alpha") -> int:
    res = client.post("/api/boards", json={"name": name}, headers=_headers(token))
    assert res.status_code == 201
    return int(res.get_json()["id"])


def _add_collaborator(
    client: FlaskClient, owner_token: str, board_id: int, username: str
) -> None:
    res = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [username]},
        headers=_headers(owner_token),
    )
    assert res.status_code == 201


def _ws_sid(ws_client: object) -> str:
    # Socket.IO v5 uses namespace sid (same as browser socket.id), distinct from eio_sid.
    eio_sid = getattr(ws_client, "eio_sid", None)
    assert isinstance(eio_sid, str) and eio_sid
    sid = socketio.server.manager.sid_from_eio_sid(eio_sid, "/")
    assert isinstance(sid, str) and sid
    return sid


def _received_by_name(ws_client: object, event_name: str) -> list[dict[str, object]]:
    received = ws_client.get_received()  # type: ignore[attr-defined]
    return [msg for msg in received if msg["name"] == event_name]


# ---------------------------------------------------------------------------
# Infrastructure & static assets checks
# ---------------------------------------------------------------------------


def test_entrypoint_uses_gevent_websocket_single_worker() -> None:
    content = (PROJECT_ROOT / "entrypoint.sh").read_text(encoding="utf-8")
    assert "geventwebsocket.gunicorn.workers.GeventWebSocketWorker" in content
    assert "--workers 1" in content
    assert "--workers 2" not in content


def test_socketio_client_vendored_and_included(client: FlaskClient) -> None:
    vendor_file = PROJECT_ROOT / "static/js/vendor/socket.io.min.js"
    realtime_file = PROJECT_ROOT / "static/js/realtime.js"
    assert vendor_file.is_file()
    assert vendor_file.stat().st_size > 10_000
    assert "Socket.IO" in vendor_file.read_text(encoding="utf-8")[:200]
    assert realtime_file.is_file()

    res = client.get("/board")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "/static/js/vendor/socket.io.min.js" in html
    assert '<script type="module" src="/static/js/board.js">' in html
    board_source = client.get("/static/js/board.js").get_data(as_text=True)
    assert "from './realtime.js'" in board_source


# ---------------------------------------------------------------------------
# Authentication & session lifecycle
# ---------------------------------------------------------------------------


def test_ws_connect_rejected_without_token() -> None:
    ws = socketio.test_client(app)
    assert not ws.is_connected()


def test_ws_connect_rejected_with_invalid_token() -> None:
    ws = socketio.test_client(app, headers=auth_cookie_header("not-a-valid-jwt"))
    assert not ws.is_connected()


def test_ws_connect_rejected_with_expired_token(client: FlaskClient) -> None:
    _, user_id = _register(client, "expireduser")
    expired_token = pyjwt.encode(
        {
            "user_id": user_id,
            "jti": "expired-jti",
            "exp": datetime.now(UTC) - timedelta(minutes=5),
        },
        app.config["SECRET_KEY"],
        algorithm="HS256",
    )
    ws = socketio.test_client(app, headers=auth_cookie_header(expired_token))
    assert not ws.is_connected()


def test_ws_connect_with_valid_token_and_disconnect_cleanup(client: FlaskClient) -> None:
    token, user_id = _register(client, "alice")
    ws = socketio.test_client(app, headers=auth_cookie_header(token))
    assert ws.is_connected()

    sid = _ws_sid(ws)
    sess = get_session(sid)
    assert sess is not None
    assert sess.user_id == user_id
    assert sess.username == "alice"
    assert sess.board_id is None
    assert sid in get_user_sids(user_id)

    # Verify user:<id> room membership by emitting directly to it.
    socketio.emit("ping:user", {"hello": "alice"}, to=f"user:{user_id}")
    msgs = _received_by_name(ws, "ping:user")
    assert len(msgs) == 1
    assert msgs[0]["args"][0] == {"hello": "alice"}

    ws.disconnect()
    assert get_session(sid) is None
    assert get_user_sids(user_id) == []


def test_ws_connect_rejected_with_query_string_only_token(client: FlaskClient) -> None:
    token, user_id = _register(client, "qsuser")
    ws = socketio.test_client(app, query_string=f"token={token}")
    assert not ws.is_connected()
    assert get_user_sids(user_id) == []


# ---------------------------------------------------------------------------
# Board room join / leave / switching
# ---------------------------------------------------------------------------


def test_board_join_permissions_and_switching(client: FlaskClient) -> None:
    owner_token, _ = _register(client, "owner")
    collab_token, _ = _register(client, "collab")
    outsider_token, _ = _register(client, "outsider")

    board1 = _create_board(client, owner_token, "Board 1")
    board2 = _create_board(client, owner_token, "Board 2")
    _add_collaborator(client, owner_token, board1, "collab")

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    ws_outsider = socketio.test_client(app, headers=auth_cookie_header(outsider_token))

    # Owner and collaborator can join board1
    res_owner = ws_owner.emit("board:join", {"board_id": board1}, callback=True)
    res_collab = ws_collab.emit("board:join", {"board_id": board1}, callback=True)
    assert res_owner == {"ok": True, "board_id": board1}
    assert res_collab == {"ok": True, "board_id": board1}
    assert len(get_board_sessions(board1)) == 2

    # Outsider is rejected
    res_out = ws_outsider.emit("board:join", {"board_id": board1}, callback=True)
    assert res_out["ok"] is False
    assert res_out["error"] == "Forbidden"
    assert len(get_board_sessions(board1)) == 2

    # Switching owner from board1 to board2 leaves board1
    res_switch = ws_owner.emit("board:join", {"board_id": board2}, callback=True)
    assert res_switch == {"ok": True, "board_id": board2}
    assert len(get_board_sessions(board1)) == 1
    assert len(get_board_sessions(board2)) == 1

    # Emitting to board1 should reach collab but NOT owner
    socketio.emit("test:ping", {"b": board1}, to=f"board:{board1}")
    assert len(_received_by_name(ws_collab, "test:ping")) == 1
    assert len(_received_by_name(ws_owner, "test:ping")) == 0

    # Leaving board1
    res_leave = ws_collab.emit("board:leave", {"board_id": board1}, callback=True)
    assert res_leave == {"ok": True}
    assert len(get_board_sessions(board1)) == 0

    ws_owner.disconnect()
    ws_collab.disconnect()
    ws_outsider.disconnect()


# ---------------------------------------------------------------------------
# Ephemeral drag broadcasts
# ---------------------------------------------------------------------------


def test_card_and_note_drag_broadcasts(client: FlaskClient) -> None:
    owner_token, owner_id = _register(client, "dragowner")
    collab_token, _ = _register(client, "dragcollab")
    other_token, _ = _register(client, "dragother")

    board1 = _create_board(client, owner_token, "Drag Board 1")
    board2 = _create_board(client, other_token, "Drag Board 2")
    _add_collaborator(client, owner_token, board1, "dragcollab")

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    ws_other = socketio.test_client(app, headers=auth_cookie_header(other_token))

    ws_owner.emit("board:join", {"board_id": board1}, callback=True)
    ws_collab.emit("board:join", {"board_id": board1}, callback=True)
    ws_other.emit("board:join", {"board_id": board2}, callback=True)

    # Clear any initial buffers
    ws_owner.get_received()
    ws_collab.get_received()
    ws_other.get_received()

    # Owner drags card on board1 -> collab receives, owner & other do NOT
    ws_owner.emit(
        "card:drag",
        {"board_id": board1, "card_id": 42, "pos_x": 123.5, "pos_y": 456.25},
    )
    collab_msgs = _received_by_name(ws_collab, "card:drag")
    assert len(collab_msgs) == 1
    assert collab_msgs[0]["args"][0] == {
        "board_id": board1,
        "card_id": 42,
        "pos_x": 123.5,
        "pos_y": 456.25,
        "user_id": owner_id,
    }
    assert _received_by_name(ws_owner, "card:drag") == []
    assert _received_by_name(ws_other, "card:drag") == []

    # Owner drags note on board1 -> collab receives, owner & other do NOT
    ws_owner.emit(
        "note:drag",
        {"board_id": board1, "note_id": 7, "pos_x": 88, "pos_y": 99},
    )
    note_msgs = _received_by_name(ws_collab, "note:drag")
    assert len(note_msgs) == 1
    assert note_msgs[0]["args"][0] == {
        "board_id": board1,
        "note_id": 7,
        "pos_x": 88.0,
        "pos_y": 99.0,
        "user_id": owner_id,
    }
    assert _received_by_name(ws_owner, "note:drag") == []
    assert _received_by_name(ws_other, "note:drag") == []

    # Other user trying to spoof drag on board1 (not joined) is ignored
    ws_other.emit(
        "card:drag",
        {"board_id": board1, "card_id": 42, "pos_x": 999, "pos_y": 999},
    )
    assert _received_by_name(ws_collab, "card:drag") == []
    assert _received_by_name(ws_owner, "card:drag") == []

    ws_owner.disconnect()
    ws_collab.disconnect()
    ws_other.disconnect()


# ---------------------------------------------------------------------------
# REST mutation broadcasts + X-Socket-ID skip_sid
# ---------------------------------------------------------------------------


def test_rest_mutations_broadcast_and_skip_actor_sid(client: FlaskClient) -> None:
    owner_token, _ = _register(client, "restowner")
    collab_token, _ = _register(client, "restcollab")

    board_id = _create_board(client, owner_token, "Sync Board")
    _add_collaborator(client, owner_token, board_id, "restcollab")

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    owner_sid = _ws_sid(ws_owner)

    assert ws_owner.emit("board:join", {"board_id": board_id}, callback=True) == {
        "ok": True,
        "board_id": board_id,
    }
    assert ws_collab.emit("board:join", {"board_id": board_id}, callback=True) == {
        "ok": True,
        "board_id": board_id,
    }
    ws_owner.get_received()
    ws_collab.get_received()

    # 1. card:created
    res_c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Suspect A", "pos_x": "100", "pos_y": "200"},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_c1.status_code == 201
    card1 = res_c1.get_json()

    assert _received_by_name(ws_owner, "card:created") == []
    msgs = _received_by_name(ws_collab, "card:created")
    assert len(msgs) == 1
    assert msgs[0]["args"][0]["board_id"] == board_id
    assert msgs[0]["args"][0]["card"]["id"] == card1["id"]
    assert msgs[0]["args"][0]["card"]["title"] == "Suspect A"

    # Create second card for connection tests
    res_c2 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Suspect B", "pos_x": "300", "pos_y": "200"},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_c2.status_code == 201
    card2 = res_c2.get_json()
    ws_owner.get_received()
    ws_collab.get_received()

    # 2. card:updated
    res_upd = client.put(
        f"/api/cards/{card1['id']}",
        json={"title": "Suspect A (Prime)", "pos_x": 150, "pos_y": 250},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_upd.status_code == 200

    assert _received_by_name(ws_owner, "card:updated") == []
    msgs = _received_by_name(ws_collab, "card:updated")
    assert len(msgs) == 1
    assert msgs[0]["args"][0]["board_id"] == board_id
    assert msgs[0]["args"][0]["card"]["title"] == "Suspect A (Prime)"
    assert msgs[0]["args"][0]["card"]["pos_x"] == 150

    # 3. connection:created
    res_conn = client.post(
        "/api/connections",
        json={"card_id_1": card1["id"], "card_id_2": card2["id"]},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_conn.status_code == 201
    conn = res_conn.get_json()

    assert _received_by_name(ws_owner, "connection:created") == []
    msgs = _received_by_name(ws_collab, "connection:created")
    assert len(msgs) == 1
    assert msgs[0]["args"][0]["board_id"] == board_id
    assert msgs[0]["args"][0]["connection"]["id"] == conn["id"]

    # 4. connection:deleted
    res_del_conn = client.delete(
        "/api/connections",
        json={"card_id_1": card1["id"], "card_id_2": card2["id"]},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_del_conn.status_code == 200

    assert _received_by_name(ws_owner, "connection:deleted") == []
    msgs = _received_by_name(ws_collab, "connection:deleted")
    assert len(msgs) == 1
    assert msgs[0]["args"][0]["board_id"] == board_id
    assert msgs[0]["args"][0]["connection_id"] == conn["id"]

    # 5. card:deleted
    res_del_card = client.delete(
        f"/api/cards/{card2['id']}",
        headers=_headers(owner_token, owner_sid),
    )
    assert res_del_card.status_code == 200

    assert _received_by_name(ws_owner, "card:deleted") == []
    msgs = _received_by_name(ws_collab, "card:deleted")
    assert len(msgs) == 1
    assert msgs[0]["args"][0] == {"board_id": board_id, "card_id": card2["id"]}

    # 6. note:created
    res_note = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Check alibi", "pos_x": 50, "pos_y": 60},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_note.status_code == 201
    note = res_note.get_json()

    assert _received_by_name(ws_owner, "note:created") == []
    msgs = _received_by_name(ws_collab, "note:created")
    assert len(msgs) == 1
    assert msgs[0]["args"][0]["board_id"] == board_id
    assert msgs[0]["args"][0]["note"]["id"] == note["id"]
    assert msgs[0]["args"][0]["note"]["content"] == "Check alibi"

    # 7. note:updated
    res_note_upd = client.put(
        f"/api/notes/{note['id']}",
        json={"content": "Alibi disproven", "pos_x": 75, "pos_y": 85},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_note_upd.status_code == 200

    assert _received_by_name(ws_owner, "note:updated") == []
    msgs = _received_by_name(ws_collab, "note:updated")
    assert len(msgs) == 1
    assert msgs[0]["args"][0]["board_id"] == board_id
    assert msgs[0]["args"][0]["note"]["content"] == "Alibi disproven"

    # 8. note:deleted
    res_note_del = client.delete(
        f"/api/notes/{note['id']}",
        headers=_headers(owner_token, owner_sid),
    )
    assert res_note_del.status_code == 200

    assert _received_by_name(ws_owner, "note:deleted") == []
    msgs = _received_by_name(ws_collab, "note:deleted")
    assert len(msgs) == 1
    assert msgs[0]["args"][0] == {"board_id": board_id, "note_id": note["id"]}

    # 9. board:renamed
    res_rename = client.patch(
        f"/api/boards/{board_id}",
        json={"name": "Case Omega"},
        headers=_headers(owner_token, owner_sid),
    )
    assert res_rename.status_code == 200

    assert _received_by_name(ws_owner, "board:renamed") == []
    msgs = _received_by_name(ws_collab, "board:renamed")
    assert len(msgs) == 1
    assert msgs[0]["args"][0] == {"board_id": board_id, "name": "Case Omega"}

    # Without X-Socket-ID, BOTH connected room members receive the broadcast
    res_rename2 = client.patch(
        f"/api/boards/{board_id}",
        json={"name": "Case Final"},
        headers=_headers(owner_token),
    )
    assert res_rename2.status_code == 200
    assert len(_received_by_name(ws_owner, "board:renamed")) == 1
    assert len(_received_by_name(ws_collab, "board:renamed")) == 1

    ws_owner.disconnect()
    ws_collab.disconnect()


def test_cors_allowed_origins_config() -> None:
    from detectiveboard.config import DEFAULT_SITE_URL, parse_cors_origins

    assert parse_cors_origins(None) == [DEFAULT_SITE_URL]
    assert parse_cors_origins("") == [DEFAULT_SITE_URL]
    assert parse_cors_origins(None, debug=True) == [
        DEFAULT_SITE_URL,
        "http://127.0.0.1:5000",
        "http://localhost:5000",
    ]
    assert parse_cors_origins("*") == "*"
    assert parse_cors_origins(
        "https://detectiveboard.it.com/, https://www.detectiveboard.it.com"
    ) == ["https://detectiveboard.it.com", "https://www.detectiveboard.it.com"]
