"""Tests for real-time notifications push and live revocation (Slice 6)."""

from flask.testing import FlaskClient

from app import app
from detectiveboard.extensions import socketio
from detectiveboard.realtime import (
    emit_board_event,
    get_board_presence,
    get_board_sessions,
    get_session,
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


def _headers(token: str, sid: str | None = None) -> dict[str, str]:
    extra = {"X-Socket-ID": sid} if sid else None
    return auth_cookie_header(token, extra)


def _create_board(client: FlaskClient, token: str, name: str = "Case Six") -> int:
    res = client.post("/api/boards", json={"name": name}, headers=_headers(token))
    assert res.status_code == 201
    return int(res.get_json()["id"])


def _create_card(
    client: FlaskClient, token: str, board_id: int, title: str = "Clue"
) -> dict[str, object]:
    res = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": title, "pos_x": "100", "pos_y": "120"},
        headers=_headers(token),
    )
    assert res.status_code == 201
    return res.get_json()


def _ws_sid(ws_client: object) -> str:
    eio_sid = getattr(ws_client, "eio_sid", None)
    assert isinstance(eio_sid, str) and eio_sid
    sid = socketio.server.manager.sid_from_eio_sid(eio_sid, "/")
    assert isinstance(sid, str) and sid
    return sid


def _drain_by_name(ws_client: object) -> dict[str, list[dict[str, object]]]:
    by_name: dict[str, list[dict[str, object]]] = {}
    for msg in ws_client.get_received():  # type: ignore[attr-defined]
        by_name.setdefault(msg["name"], []).append(msg)
    return by_name


# ---------------------------------------------------------------------------
# UI container check
# ---------------------------------------------------------------------------


def test_board_page_renders_toast_container(client: FlaskClient) -> None:
    res = client.get("/board")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'id="toast-container"' in html


# ---------------------------------------------------------------------------
# Sharing pushes notification:new + board:shared to user:<target_id>
# ---------------------------------------------------------------------------


def test_share_board_pushes_notification_and_board_shared_events(
    client: FlaskClient,
) -> None:
    owner_token, _ = _register(client, "rt_share_owner")
    alice_token, _ = _register(client, "rt_share_alice")
    bob_token, _ = _register(client, "rt_share_bob")

    board1 = _create_board(client, owner_token, "Syndicate File")
    board2 = _create_board(client, owner_token, "Harbor Lead")

    ws_alice = socketio.test_client(app, headers=auth_cookie_header(alice_token))
    ws_bob = socketio.test_client(app, headers=auth_cookie_header(bob_token))
    _drain_by_name(ws_alice)
    _drain_by_name(ws_bob)

    # Share board1 with Alice and Bob at once
    res = client.post(
        f"/api/boards/{board1}/collaborators",
        json={"usernames": ["rt_share_alice", "rt_share_bob"]},
        headers=_headers(owner_token),
    )
    assert res.status_code == 201

    for ws in (ws_alice, ws_bob):
        events = _drain_by_name(ws)
        assert len(events.get("notification:new", [])) == 1
        notif_payload = events["notification:new"][0]["args"][0]
        assert notif_payload["unread_count"] == 1
        notif = notif_payload["notification"]
        assert notif["type"] == "board_shared"
        assert notif["board_id"] == board1
        assert notif["board_name"] == "Syndicate File"
        assert notif["actor_username"] == "rt_share_owner"
        assert notif["is_read"] is False

        assert len(events.get("board:shared", [])) == 1
        assert events["board:shared"][0]["args"][0] == {
            "board_id": board1,
            "board_name": "Syndicate File",
            "owner_username": "rt_share_owner",
        }

    # Re-adding Alice idempotently should emit nothing
    res_dup = client.post(
        f"/api/boards/{board1}/collaborators",
        json={"usernames": ["rt_share_alice"]},
        headers=_headers(owner_token),
    )
    assert res_dup.status_code == 200
    assert _drain_by_name(ws_alice) == {}

    # Sharing board2 with Alice increments unread_count to 2
    res2 = client.post(
        f"/api/boards/{board2}/collaborators",
        json={"usernames": ["rt_share_alice"]},
        headers=_headers(owner_token),
    )
    assert res2.status_code == 201
    alice_events = _drain_by_name(ws_alice)
    assert alice_events["notification:new"][0]["args"][0]["unread_count"] == 2
    assert alice_events["board:shared"][0]["args"][0]["board_id"] == board2
    assert _drain_by_name(ws_bob) == {}

    ws_alice.disconnect()
    ws_bob.disconnect()


# ---------------------------------------------------------------------------
# Live revocation (single) — multi-tab eviction, presence/cursor cleanup, zero leakage
# ---------------------------------------------------------------------------


def test_revoke_single_collaborator_evicts_all_tabs_and_blocks_subsequent_events(
    client: FlaskClient,
) -> None:
    owner_token, owner_id = _register(client, "rt_rev_owner")
    collab_token, collab_id = _register(client, "rt_rev_collab")

    board_id = _create_board(client, owner_token, "Confidential Board")
    card = _create_card(client, owner_token, board_id, "Initial Clue")
    card_id = int(card["id"])

    res_add = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["rt_rev_collab"]},
        headers=_headers(owner_token),
    )
    assert res_add.status_code == 201

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab_tab1 = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    ws_collab_tab2 = socketio.test_client(app, headers=auth_cookie_header(collab_token))

    assert ws_owner.emit("board:join", {"board_id": board_id}, callback=True) == {
        "ok": True,
        "board_id": board_id,
    }
    assert ws_collab_tab1.emit("board:join", {"board_id": board_id}, callback=True) == {
        "ok": True,
        "board_id": board_id,
    }
    assert ws_collab_tab2.emit("board:join", {"board_id": board_id}, callback=True) == {
        "ok": True,
        "board_id": board_id,
    }
    _drain_by_name(ws_owner)
    _drain_by_name(ws_collab_tab1)
    _drain_by_name(ws_collab_tab2)

    # Owner revokes collaborator
    res_rev = client.delete(
        f"/api/boards/{board_id}/collaborators/{collab_id}",
        headers=_headers(owner_token),
    )
    assert res_rev.status_code == 200

    # Both tabs of the revoked collaborator receive board:revoked + notification:new
    for tab in (ws_collab_tab1, ws_collab_tab2):
        tab_events = _drain_by_name(tab)
        assert len(tab_events.get("board:revoked", [])) == 1
        assert tab_events["board:revoked"][0]["args"][0] == {
            "board_id": board_id,
            "board_name": "Confidential Board",
        }
        assert len(tab_events.get("notification:new", [])) == 1
        notif_payload = tab_events["notification:new"][0]["args"][0]
        assert notif_payload["notification"]["type"] == "access_revoked"
        assert notif_payload["notification"]["board_id"] == board_id
        assert notif_payload["unread_count"] == 2  # board_shared + access_revoked

        sess = get_session(_ws_sid(tab))
        assert sess is not None
        assert sess.board_id is None

    # Owner still in the room receives presence:update (only owner) + cursor:remove (collab)
    owner_events = _drain_by_name(ws_owner)
    assert len(owner_events.get("presence:update", [])) == 1
    assert owner_events["presence:update"][0]["args"][0] == {
        "board_id": board_id,
        "users": [
            {
                "user_id": owner_id,
                "username": "rt_rev_owner",
                "color": user_color(owner_id),
            }
        ],
    }
    assert len(owner_events.get("cursor:remove", [])) == 1
    assert owner_events["cursor:remove"][0]["args"][0] == {
        "board_id": board_id,
        "user_id": collab_id,
    }
    assert get_board_presence(board_id) == [
        {
            "user_id": owner_id,
            "username": "rt_rev_owner",
            "color": user_color(owner_id),
        }
    ]

    # Subsequent board mutations MUST NOT reach either tab of the revoked user
    _create_card(client, owner_token, board_id, "Secret Post-Revoke Clue")
    ws_owner.emit(
        "card:drag",
        {"board_id": board_id, "card_id": card_id, "pos_x": 300, "pos_y": 400},
    )
    ws_owner.emit("cursor:move", {"board_id": board_id, "x": 50, "y": 60})

    assert _drain_by_name(ws_collab_tab1) == {}
    assert _drain_by_name(ws_collab_tab2) == {}

    # Ephemeral drag/cursor events sent by the revoked user MUST be ignored
    ws_collab_tab1.emit(
        "card:drag",
        {"board_id": board_id, "card_id": card_id, "pos_x": 999, "pos_y": 999},
    )
    ws_collab_tab1.emit(
        "note:drag",
        {"board_id": board_id, "note_id": 1, "pos_x": 999, "pos_y": 999},
    )
    ws_collab_tab1.emit("cursor:move", {"board_id": board_id, "x": 999, "y": 999})
    owner_after = _drain_by_name(ws_owner)
    assert "card:drag" not in owner_after
    assert "note:drag" not in owner_after
    assert "cursor:move" not in owner_after

    # Re-joining the board is forbidden
    assert ws_collab_tab1.emit("board:join", {"board_id": board_id}, callback=True) == {
        "ok": False,
        "error": "Forbidden",
    }

    ws_owner.disconnect()
    ws_collab_tab1.disconnect()
    ws_collab_tab2.disconnect()


# ---------------------------------------------------------------------------
# Bulk collaborator revocation
# ---------------------------------------------------------------------------


def test_revoke_bulk_collaborators_evicts_removed_only(client: FlaskClient) -> None:
    owner_token, owner_id = _register(client, "rt_bulk_owner")
    alice_token, alice_id = _register(client, "rt_bulk_alice")
    bob_token, bob_id = _register(client, "rt_bulk_bob")
    carol_token, carol_id = _register(client, "rt_bulk_carol")

    board_id = _create_board(client, owner_token, "Bulk Case")
    res_add = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["rt_bulk_alice", "rt_bulk_bob", "rt_bulk_carol"]},
        headers=_headers(owner_token),
    )
    assert res_add.status_code == 201

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_alice = socketio.test_client(app, headers=auth_cookie_header(alice_token))
    ws_bob = socketio.test_client(app, headers=auth_cookie_header(bob_token))
    ws_carol = socketio.test_client(app, headers=auth_cookie_header(carol_token))

    for ws in (ws_owner, ws_alice, ws_bob, ws_carol):
        assert ws.emit("board:join", {"board_id": board_id}, callback=True) == {
            "ok": True,
            "board_id": board_id,
        }
    for ws in (ws_owner, ws_alice, ws_bob, ws_carol):
        _drain_by_name(ws)

    # Bulk revoke Alice and Bob; Carol stays
    res_bulk = client.delete(
        f"/api/boards/{board_id}/collaborators",
        json={"user_ids": [alice_id, bob_id]},
        headers=_headers(owner_token),
    )
    assert res_bulk.status_code == 200

    for ws in (ws_alice, ws_bob):
        ev = _drain_by_name(ws)
        assert len(ev.get("board:revoked", [])) == 1
        assert ev["board:revoked"][0]["args"][0]["board_id"] == board_id
        assert len(ev.get("notification:new", [])) == 1
        assert ev["notification:new"][0]["args"][0]["notification"]["type"] == "access_revoked"

    # Carol is NOT revoked and sees updated presence + cursor removals
    carol_ev = _drain_by_name(ws_carol)
    assert "board:revoked" not in carol_ev
    removed_cursor_ids = {
        m["args"][0]["user_id"] for m in carol_ev.get("cursor:remove", [])
    }
    assert removed_cursor_ids == {alice_id, bob_id}
    final_presence_users = {
        u["user_id"] for u in get_board_presence(board_id)
    }
    assert final_presence_users == {owner_id, carol_id}

    # Subsequent board mutation reaches Carol, but NOT Alice or Bob
    _create_card(client, owner_token, board_id, "For Carol Only")
    assert len(_drain_by_name(ws_carol).get("card:created", [])) == 1
    assert _drain_by_name(ws_alice) == {}
    assert _drain_by_name(ws_bob) == {}

    for ws in (ws_owner, ws_alice, ws_bob, ws_carol):
        ws.disconnect()


# ---------------------------------------------------------------------------
# Leaving a board pushes collaborator:left + notification:new to owner & evicts leaver
# ---------------------------------------------------------------------------


def test_leave_board_notifies_owner_and_evicts_leaver(client: FlaskClient) -> None:
    owner_token, owner_id = _register(client, "rt_leave_owner")
    collab_token, collab_id = _register(client, "rt_leave_collab")

    board_id = _create_board(client, owner_token, "Shared Investigation")
    res_add = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["rt_leave_collab"]},
        headers=_headers(owner_token),
    )
    assert res_add.status_code == 201

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab_tab1 = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    ws_collab_tab2 = socketio.test_client(app, headers=auth_cookie_header(collab_token))

    for ws in (ws_owner, ws_collab_tab1, ws_collab_tab2):
        assert ws.emit("board:join", {"board_id": board_id}, callback=True) == {
            "ok": True,
            "board_id": board_id,
        }
    for ws in (ws_owner, ws_collab_tab1, ws_collab_tab2):
        _drain_by_name(ws)

    # Collaborator leaves the board
    res_leave = client.post(
        f"/api/boards/{board_id}/leave",
        headers=_headers(collab_token),
    )
    assert res_leave.status_code == 200

    # Owner gets collaborator:left, notification:new, presence:update, and cursor:remove
    owner_events = _drain_by_name(ws_owner)
    assert len(owner_events.get("collaborator:left", [])) == 1
    assert owner_events["collaborator:left"][0]["args"][0] == {
        "board_id": board_id,
        "user_id": collab_id,
        "username": "rt_leave_collab",
    }
    assert len(owner_events.get("notification:new", [])) == 1
    notif_payload = owner_events["notification:new"][0]["args"][0]
    assert notif_payload["unread_count"] == 1
    assert notif_payload["notification"]["type"] == "collaborator_left"
    assert notif_payload["notification"]["actor_username"] == "rt_leave_collab"
    assert notif_payload["notification"]["board_id"] == board_id

    assert len(owner_events.get("presence:update", [])) == 1
    assert [u["user_id"] for u in owner_events["presence:update"][0]["args"][0]["users"]] == [
        owner_id
    ]
    assert len(owner_events.get("cursor:remove", [])) == 1
    assert owner_events["cursor:remove"][0]["args"][0] == {
        "board_id": board_id,
        "user_id": collab_id,
    }

    # Both tabs of leaver are evicted and receive no subsequent board mutations
    for tab in (ws_collab_tab1, ws_collab_tab2):
        sess = get_session(_ws_sid(tab))
        assert sess is not None
        assert sess.board_id is None
        _drain_by_name(tab)

    _create_card(client, owner_token, board_id, "After Leave Card")
    assert _drain_by_name(ws_collab_tab1) == {}
    assert _drain_by_name(ws_collab_tab2) == {}

    ws_owner.disconnect()
    ws_collab_tab1.disconnect()
    ws_collab_tab2.disconnect()


# ---------------------------------------------------------------------------
# Deleting a shared board notifies collaborators, evicts room, and prevents leakage
# ---------------------------------------------------------------------------


def test_delete_shared_board_notifies_and_evicts_all_members(
    client: FlaskClient,
) -> None:
    owner_token, _ = _register(client, "rt_del_owner")
    onboard_token, _ = _register(client, "rt_del_onboard")
    offboard_token, _ = _register(client, "rt_del_offboard")

    board_id = _create_board(client, owner_token, "Doomed Board")
    res_add = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["rt_del_onboard", "rt_del_offboard"]},
        headers=_headers(owner_token),
    )
    assert res_add.status_code == 201

    ws_owner_tab1 = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_owner_tab2 = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_onboard = socketio.test_client(app, headers=auth_cookie_header(onboard_token))
    ws_offboard = socketio.test_client(app, headers=auth_cookie_header(offboard_token))

    # Owner tabs 1 & 2 and onboard collaborator join the board; offboard stays in lobby
    for ws in (ws_owner_tab1, ws_owner_tab2, ws_onboard):
        assert ws.emit("board:join", {"board_id": board_id}, callback=True) == {
            "ok": True,
            "board_id": board_id,
        }
    for ws in (ws_owner_tab1, ws_owner_tab2, ws_onboard, ws_offboard):
        _drain_by_name(ws)

    # Owner tab 1 deletes the board, passing its X-Socket-ID
    owner_tab1_sid = _ws_sid(ws_owner_tab1)
    res_del = client.delete(
        f"/api/boards/{board_id}",
        headers=_headers(owner_token, sid=owner_tab1_sid),
    )
    assert res_del.status_code == 200

    expected_payload = {"board_id": board_id, "board_name": "Doomed Board"}

    # Initiating owner tab1 is skipped from board:deleted echo
    assert _drain_by_name(ws_owner_tab1).get("board:deleted", []) == []

    # Owner's other tab on the board receives board:deleted
    owner_tab2_ev = _drain_by_name(ws_owner_tab2)
    assert len(owner_tab2_ev.get("board:deleted", [])) == 1
    assert owner_tab2_ev["board:deleted"][0]["args"][0] == expected_payload

    # Both collaborators (on-board and off-board) receive board:deleted
    onboard_ev = _drain_by_name(ws_onboard)
    assert len(onboard_ev.get("board:deleted", [])) >= 1
    assert onboard_ev["board:deleted"][0]["args"][0] == expected_payload

    offboard_ev = _drain_by_name(ws_offboard)
    assert len(offboard_ev.get("board:deleted", [])) == 1
    assert offboard_ev["board:deleted"][0]["args"][0] == expected_payload

    # All active room sessions are evicted
    assert get_board_sessions(board_id) == []
    for ws in (ws_owner_tab1, ws_owner_tab2, ws_onboard):
        sess = get_session(_ws_sid(ws))
        assert sess is not None
        assert sess.board_id is None

    # Subsequent broadcasts to the deleted board room do not leak to evicted clients
    emit_board_event(board_id, "card:created", {"board_id": board_id, "card": {"id": 999}})
    assert _drain_by_name(ws_owner_tab1) == {}
    assert _drain_by_name(ws_owner_tab2) == {}
    assert _drain_by_name(ws_onboard) == {}
    assert _drain_by_name(ws_offboard) == {}

    for ws in (ws_owner_tab1, ws_owner_tab2, ws_onboard, ws_offboard):
        ws.disconnect()
