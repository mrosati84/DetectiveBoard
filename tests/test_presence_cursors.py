"""Tests for Figma-style live cursors and online presence (Slice 5)."""

import math

from flask.testing import FlaskClient

from app import app
from detectiveboard.extensions import socketio
from detectiveboard.realtime import (
    CURSOR_PALETTE,
    get_board_presence,
    user_color,
)
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _register(client: FlaskClient, username: str) -> tuple[str, int]:
    res = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert res.status_code == 201
    token = extract_auth_cookie(res)
    return token, int(res.get_json()["user"]["id"])


def _headers(token: str) -> dict[str, str]:
    return auth_cookie_header(token)


def _create_board(client: FlaskClient, token: str, name: str = "Presence Case") -> int:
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


def _received_by_name(ws_client: object, event_name: str) -> list[dict[str, object]]:
    received = ws_client.get_received()  # type: ignore[attr-defined]
    return [msg for msg in received if msg["name"] == event_name]


def _drain_by_name(ws_client: object) -> dict[str, list[dict[str, object]]]:
    by_name: dict[str, list[dict[str, object]]] = {}
    for msg in ws_client.get_received():  # type: ignore[attr-defined]
        by_name.setdefault(msg["name"], []).append(msg)
    return by_name


# ---------------------------------------------------------------------------
# Color assignment & HTML structure
# ---------------------------------------------------------------------------


def test_user_color_is_deterministic_and_in_palette() -> None:
    for uid in (1, 2, 7, 42, 999):
        c1 = user_color(uid)
        c2 = user_color(uid)
        assert c1 == c2
        assert c1 in CURSOR_PALETTE

    distinct_colors = {user_color(uid) for uid in range(len(CURSOR_PALETTE))}
    assert len(distinct_colors) == len(CURSOR_PALETTE)


def test_board_page_renders_cursors_layer_and_presence_bar(client: FlaskClient) -> None:
    res = client.get("/board")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'id="cursors-layer"' in html
    assert 'id="presence-bar"' in html


# ---------------------------------------------------------------------------
# Presence lifecycle: join, switch, leave, disconnect
# ---------------------------------------------------------------------------


def test_presence_updates_on_join_switch_leave_and_disconnect(
    client: FlaskClient,
) -> None:
    owner_token, owner_id = _register(client, "pres_owner")
    collab_token, collab_id = _register(client, "pres_collab")

    board1 = _create_board(client, owner_token, "Board One")
    board2 = _create_board(client, owner_token, "Board Two")
    _add_collaborator(client, owner_token, board1, "pres_collab")

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))

    # 1. Owner joins board1 -> receives presence:update with [owner]
    assert ws_owner.emit("board:join", {"board_id": board1}, callback=True) == {
        "ok": True,
        "board_id": board1,
    }
    msgs = _received_by_name(ws_owner, "presence:update")
    assert len(msgs) == 1
    assert msgs[0]["args"][0] == {
        "board_id": board1,
        "users": [
            {
                "user_id": owner_id,
                "username": "pres_owner",
                "color": user_color(owner_id),
            }
        ],
    }

    # 2. Collab joins board1 -> BOTH receive presence:update sorted by user_id
    assert ws_collab.emit("board:join", {"board_id": board1}, callback=True) == {
        "ok": True,
        "board_id": board1,
    }
    expected_both = sorted(
        [
            {
                "user_id": owner_id,
                "username": "pres_owner",
                "color": user_color(owner_id),
            },
            {
                "user_id": collab_id,
                "username": "pres_collab",
                "color": user_color(collab_id),
            },
        ],
        key=lambda u: u["user_id"],
    )
    owner_msgs = _received_by_name(ws_owner, "presence:update")
    collab_msgs = _received_by_name(ws_collab, "presence:update")
    assert len(owner_msgs) == 1
    assert len(collab_msgs) == 1
    assert owner_msgs[0]["args"][0] == {"board_id": board1, "users": expected_both}
    assert collab_msgs[0]["args"][0] == {"board_id": board1, "users": expected_both}

    # 3. Owner switches from board1 to board2:
    #    - board1 gets presence:update ([collab]) + cursor:remove (owner)
    #    - board2 gets presence:update ([owner])
    assert ws_owner.emit("board:join", {"board_id": board2}, callback=True) == {
        "ok": True,
        "board_id": board2,
    }
    collab_events = _drain_by_name(ws_collab)
    assert len(collab_events.get("presence:update", [])) == 1
    assert collab_events["presence:update"][0]["args"][0] == {
        "board_id": board1,
        "users": [
            {
                "user_id": collab_id,
                "username": "pres_collab",
                "color": user_color(collab_id),
            }
        ],
    }
    assert len(collab_events.get("cursor:remove", [])) == 1
    assert collab_events["cursor:remove"][0]["args"][0] == {
        "board_id": board1,
        "user_id": owner_id,
    }

    owner_events = _drain_by_name(ws_owner)
    assert len(owner_events.get("presence:update", [])) == 1
    assert owner_events["presence:update"][0]["args"][0] == {
        "board_id": board2,
        "users": [
            {
                "user_id": owner_id,
                "username": "pres_owner",
                "color": user_color(owner_id),
            }
        ],
    }

    # 4. Owner rejoins board1, then collab leaves board1 via board:leave
    ws_owner.emit("board:join", {"board_id": board1}, callback=True)
    ws_owner.get_received()
    ws_collab.get_received()

    assert ws_collab.emit("board:leave", {"board_id": board1}, callback=True) == {
        "ok": True
    }
    owner_events = _drain_by_name(ws_owner)
    assert len(owner_events.get("presence:update", [])) == 1
    assert owner_events["presence:update"][0]["args"][0] == {
        "board_id": board1,
        "users": [
            {
                "user_id": owner_id,
                "username": "pres_owner",
                "color": user_color(owner_id),
            }
        ],
    }
    assert len(owner_events.get("cursor:remove", [])) == 1
    assert owner_events["cursor:remove"][0]["args"][0] == {
        "board_id": board1,
        "user_id": collab_id,
    }

    # 5. Collab rejoins board1, then disconnects -> owner gets presence:update + cursor:remove
    ws_collab.emit("board:join", {"board_id": board1}, callback=True)
    ws_owner.get_received()
    ws_collab.disconnect()

    owner_events = _drain_by_name(ws_owner)
    assert len(owner_events.get("presence:update", [])) == 1
    assert owner_events["presence:update"][0]["args"][0]["users"] == [
        {
            "user_id": owner_id,
            "username": "pres_owner",
            "color": user_color(owner_id),
        }
    ]
    assert len(owner_events.get("cursor:remove", [])) == 1
    assert owner_events["cursor:remove"][0]["args"][0] == {
        "board_id": board1,
        "user_id": collab_id,
    }

    ws_owner.disconnect()
    assert get_board_presence(board1) == []


# ---------------------------------------------------------------------------
# Multi-tab deduplication
# ---------------------------------------------------------------------------


def test_multitab_presence_deduplication_and_cursor_remove(client: FlaskClient) -> None:
    owner_token, owner_id = _register(client, "mt_owner")
    collab_token, collab_id = _register(client, "mt_collab")

    board_id = _create_board(client, owner_token, "Multi-Tab Board")
    _add_collaborator(client, owner_token, board_id, "mt_collab")

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab_tab1 = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    ws_collab_tab2 = socketio.test_client(app, headers=auth_cookie_header(collab_token))

    ws_owner.emit("board:join", {"board_id": board_id}, callback=True)
    ws_collab_tab1.emit("board:join", {"board_id": board_id}, callback=True)
    ws_owner.get_received()

    # Second tab of same collaborator joins -> still deduplicated to 2 users total
    ws_collab_tab2.emit("board:join", {"board_id": board_id}, callback=True)
    presence = get_board_presence(board_id)
    assert [u["user_id"] for u in presence] == sorted([owner_id, collab_id])

    owner_msgs = _received_by_name(ws_owner, "presence:update")
    assert len(owner_msgs) == 1
    assert len(owner_msgs[0]["args"][0]["users"]) == 2

    # Disconnecting tab 1 keeps collab present and must NOT emit cursor:remove
    ws_collab_tab1.disconnect()
    owner_events = _drain_by_name(ws_owner)
    assert len(owner_events.get("presence:update", [])) == 1
    assert [u["user_id"] for u in owner_events["presence:update"][0]["args"][0]["users"]] == sorted(
        [owner_id, collab_id]
    )
    assert owner_events.get("cursor:remove", []) == []

    # Disconnecting tab 2 removes collab from presence AND emits cursor:remove
    ws_collab_tab2.disconnect()
    owner_events = _drain_by_name(ws_owner)
    assert len(owner_events.get("presence:update", [])) == 1
    assert owner_events["presence:update"][0]["args"][0]["users"] == [
        {
            "user_id": owner_id,
            "username": "mt_owner",
            "color": user_color(owner_id),
        }
    ]
    assert len(owner_events.get("cursor:remove", [])) == 1
    assert owner_events["cursor:remove"][0]["args"][0] == {
        "board_id": board_id,
        "user_id": collab_id,
    }

    ws_owner.disconnect()


# ---------------------------------------------------------------------------
# Cursor movement relay & validation
# ---------------------------------------------------------------------------


def test_cursor_move_relay_and_validation(client: FlaskClient) -> None:
    owner_token, owner_id = _register(client, "cur_owner")
    collab_token, _ = _register(client, "cur_collab")
    outsider_token, _ = _register(client, "cur_outsider")

    board1 = _create_board(client, owner_token, "Cursor Board 1")
    board2 = _create_board(client, outsider_token, "Cursor Board 2")
    _add_collaborator(client, owner_token, board1, "cur_collab")

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    ws_outsider = socketio.test_client(app, headers=auth_cookie_header(outsider_token))

    ws_owner.emit("board:join", {"board_id": board1}, callback=True)
    ws_collab.emit("board:join", {"board_id": board1}, callback=True)
    ws_outsider.emit("board:join", {"board_id": board2}, callback=True)

    ws_owner.get_received()
    ws_collab.get_received()
    ws_outsider.get_received()

    # Valid cursor:move -> relayed to collab with user_id, username, color, x, y; not echoed to owner or outsider
    ws_owner.emit("cursor:move", {"board_id": board1, "x": 312.5, "y": -48})
    collab_msgs = _received_by_name(ws_collab, "cursor:move")
    assert len(collab_msgs) == 1
    assert collab_msgs[0]["args"][0] == {
        "board_id": board1,
        "user_id": owner_id,
        "username": "cur_owner",
        "color": user_color(owner_id),
        "x": 312.5,
        "y": -48.0,
    }
    assert _received_by_name(ws_owner, "cursor:move") == []
    assert _received_by_name(ws_outsider, "cursor:move") == []

    # Spoofed board_id from outsider (in board2, not board1) is ignored
    ws_outsider.emit("cursor:move", {"board_id": board1, "x": 10, "y": 20})
    assert _received_by_name(ws_collab, "cursor:move") == []
    assert _received_by_name(ws_owner, "cursor:move") == []

    # Invalid payloads are ignored
    for bad_payload in (
        None,
        "bad",
        {"board_id": board1, "x": "100", "y": 200},
        {"board_id": board1, "x": True, "y": 200},
        {"board_id": board1, "x": math.nan, "y": 200},
        {"board_id": board1, "x": math.inf, "y": 200},
        {"board_id": board1, "x": 100},
    ):
        ws_owner.emit("cursor:move", bad_payload)
    assert _received_by_name(ws_collab, "cursor:move") == []

    ws_owner.disconnect()
    ws_collab.disconnect()
    ws_outsider.disconnect()
