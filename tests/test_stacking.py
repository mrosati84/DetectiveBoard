"""Backend, realtime, and shared-board tests for unified card/note z_index stacking."""

from __future__ import annotations

from typing import cast

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app import app
from detectiveboard.extensions import socketio
from detectiveboard.services.stacking import Z_INDEX_COMPACT_THRESHOLD
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _json(resp: TestResponse) -> dict[str, object]:
    body = cast("dict[str, object] | None", resp.get_json())
    assert body is not None, f"expected JSON body, got: {resp.get_data(as_text=True)}"
    return body


def _auth(token: str, sid: str | None = None) -> dict[str, str]:
    extra = {"X-Socket-ID": sid} if sid else None
    return auth_cookie_header(token, extra)


def _register(client: FlaskClient, username: str) -> str:
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert resp.status_code == 201
    return extract_auth_cookie(resp)


def _create_board(client: FlaskClient, token: str, name: str = "Case") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_auth(token))
    assert resp.status_code == 201
    return cast("int", _json(resp)["id"])


def _create_card(
    client: FlaskClient,
    token: str,
    board_id: int,
    title: str,
    *,
    sid: str | None = None,
) -> dict[str, object]:
    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": title, "pos_x": "100", "pos_y": "100"},
        content_type="multipart/form-data",
        headers=_auth(token, sid),
    )
    assert resp.status_code == 201
    return _json(resp)


def _create_note(
    client: FlaskClient,
    token: str,
    board_id: int,
    content: str,
    *,
    sid: str | None = None,
) -> dict[str, object]:
    resp = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": content, "pos_x": 120, "pos_y": 120},
        headers=_auth(token, sid),
    )
    assert resp.status_code == 201
    return _json(resp)


def _ws_sid(ws_client: object) -> str:
    eio_sid = getattr(ws_client, "eio_sid", None)
    assert isinstance(eio_sid, str) and eio_sid
    sid = socketio.server.manager.sid_from_eio_sid(eio_sid, "/")
    assert isinstance(sid, str) and sid
    return sid


def test_creation_assigns_unified_incrementing_z_index(client: FlaskClient) -> None:
    token = _register(client, "stack_creator")
    board1 = _create_board(client, token, "Board 1")
    board2 = _create_board(client, token, "Board 2")

    c1 = _create_card(client, token, board1, "Card 1")
    n1 = _create_note(client, token, board1, "Note 1")
    c2 = _create_card(client, token, board1, "Card 2")
    n2 = _create_note(client, token, board1, "Note 2")

    assert c1["z_index"] == 1
    assert n1["z_index"] == 2
    assert c2["z_index"] == 3
    assert n2["z_index"] == 4

    # Independent per board
    b2_note = _create_note(client, token, board2, "Other board note")
    assert b2_note["z_index"] == 1

    # board_contents returns persisted z_index values
    board_data = _json(client.get(f"/api/boards/{board1}", headers=_auth(token)))
    cards = cast("list[dict[str, object]]", board_data["cards"])
    notes = cast("list[dict[str, object]]", board_data["notes"])
    assert [(c["id"], c["z_index"]) for c in cards] == [(c1["id"], 1), (c2["id"], 3)]
    assert [(n["id"], n["z_index"]) for n in notes] == [(n1["id"], 2), (n2["id"], 4)]


def test_update_card_and_note_z_index_and_validation(client: FlaskClient) -> None:
    token = _register(client, "stack_updater")
    board_id = _create_board(client, token)
    c1 = _create_card(client, token, board_id, "Card 1")
    n1 = _create_note(client, token, board_id, "Note 1")

    # Update card z_index alongside position
    resp = client.put(
        f"/api/cards/{c1['id']}",
        json={"pos_x": 250, "pos_y": 300, "z_index": 5},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert _json(resp)["z_index"] == 5

    # Update note z_index
    resp = client.put(
        f"/api/notes/{n1['id']}",
        json={"pos_x": 260, "pos_y": 310, "z_index": 6},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert _json(resp)["z_index"] == 6

    # Reject non-integer / boolean z_index
    for bad_value in ("5", 5.5, True, None):
        r_card = client.put(
            f"/api/cards/{c1['id']}",
            json={"z_index": bad_value},
            headers=_auth(token),
        )
        assert r_card.status_code == 400
        r_note = client.put(
            f"/api/notes/{n1['id']}",
            json={"z_index": bad_value},
            headers=_auth(token),
        )
        assert r_note.status_code == 400

    # Persisted on reload
    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    cards = cast("list[dict[str, object]]", board_data["cards"])
    notes = cast("list[dict[str, object]]", board_data["notes"])
    assert cards[0]["z_index"] == 5
    assert notes[0]["z_index"] == 6


def test_z_index_threshold_compaction_on_update_and_create(client: FlaskClient) -> None:
    token = _register(client, "stack_compact")
    board_id = _create_board(client, token)
    c1 = _create_card(client, token, board_id, "Card 1")  # z=1
    n1 = _create_note(client, token, board_id, "Note 1")  # z=2
    c2 = _create_card(client, token, board_id, "Card 2")  # z=3

    # Pushing c1 past Z_INDEX_COMPACT_THRESHOLD compacts board to 1..3 preserving order:
    # n1 (2) -> 1, c2 (3) -> 2, c1 (10001) -> 3
    resp = client.put(
        f"/api/cards/{c1['id']}",
        json={"z_index": Z_INDEX_COMPACT_THRESHOLD + 1},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert _json(resp)["z_index"] == 3

    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    cards = {c["id"]: c["z_index"] for c in cast("list[dict[str, object]]", board_data["cards"])}
    notes = {n["id"]: n["z_index"] for n in cast("list[dict[str, object]]", board_data["notes"])}
    assert notes[n1["id"]] == 1
    assert cards[c2["id"]] == 2
    assert cards[c1["id"]] == 3

    # Hitting the threshold on creation also compacts first and assigns N + 1
    resp2 = client.put(
        f"/api/notes/{n1['id']}",
        json={"z_index": Z_INDEX_COMPACT_THRESHOLD},
        headers=_auth(token),
    )
    assert resp2.status_code == 200
    assert _json(resp2)["z_index"] == Z_INDEX_COMPACT_THRESHOLD

    n2 = _create_note(client, token, board_id, "Note 2")
    assert n2["z_index"] == 4

    board_data2 = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    cards2 = {c["id"]: c["z_index"] for c in cast("list[dict[str, object]]", board_data2["cards"])}
    notes2 = {n["id"]: n["z_index"] for n in cast("list[dict[str, object]]", board_data2["notes"])}
    assert cards2[c2["id"]] == 1
    assert cards2[c1["id"]] == 2
    assert notes2[n1["id"]] == 3
    assert notes2[n2["id"]] == 4


def test_shared_board_payload_includes_z_index(client: FlaskClient) -> None:
    token = _register(client, "stack_share")
    board_id = _create_board(client, token)
    c1 = _create_card(client, token, board_id, "Card 1")
    n1 = _create_note(client, token, board_id, "Note 1")
    c2 = _create_card(client, token, board_id, "Card 2")

    # Reorder so c1 is on top of c2 and n1
    client.put(f"/api/cards/{c1['id']}", json={"z_index": 10}, headers=_auth(token))

    share_resp = client.post(f"/api/boards/{board_id}/share", headers=_auth(token))
    assert share_resp.status_code in (200, 201)
    share_token = cast("str", _json(share_resp)["share_token"])

    shared = _json(client.get(f"/api/share/{share_token}"))
    cards = cast("list[dict[str, object]]", shared["cards"])
    notes = cast("list[dict[str, object]]", shared["notes"])
    assert [(c["id"], c["z_index"]) for c in cards] == [(c2["id"], 3), (c1["id"], 10)]
    assert [(n["id"], n["z_index"]) for n in notes] == [(n1["id"], 2)]


def test_realtime_events_include_z_index(client: FlaskClient) -> None:
    owner_token = _register(client, "stack_rt_owner")
    collab_token = _register(client, "stack_rt_collab")
    board_id = _create_board(client, owner_token)
    res = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["stack_rt_collab"]},
        headers=_auth(owner_token),
    )
    assert res.status_code == 201

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    try:
        assert ws_owner.is_connected()
        assert ws_collab.is_connected()
        ws_owner.emit("board:join", {"board_id": board_id})
        ws_collab.emit("board:join", {"board_id": board_id})
        ws_collab.get_received()  # drain presence events

        owner_sid = _ws_sid(ws_owner)

        # card:created includes z_index
        card = _create_card(client, owner_token, board_id, "RT Card", sid=owner_sid)
        created_msgs = [m for m in ws_collab.get_received() if m["name"] == "card:created"]
        assert len(created_msgs) == 1
        assert created_msgs[0]["args"][0]["card"]["z_index"] == 1

        # note:created includes z_index
        note = _create_note(client, owner_token, board_id, "RT Note", sid=owner_sid)
        note_created = [m for m in ws_collab.get_received() if m["name"] == "note:created"]
        assert len(note_created) == 1
        assert note_created[0]["args"][0]["note"]["z_index"] == 2

        # card:drag forwards z_index
        ws_owner.emit(
            "card:drag",
            {
                "board_id": board_id,
                "card_id": card["id"],
                "pos_x": 150,
                "pos_y": 160,
                "z_index": 3,
            },
        )
        drag_msgs = [m for m in ws_collab.get_received() if m["name"] == "card:drag"]
        assert len(drag_msgs) == 1
        assert drag_msgs[0]["args"][0]["z_index"] == 3

        # note:drag forwards z_index
        ws_owner.emit(
            "note:drag",
            {
                "board_id": board_id,
                "note_id": note["id"],
                "pos_x": 180,
                "pos_y": 190,
                "z_index": 4,
            },
        )
        note_drag = [m for m in ws_collab.get_received() if m["name"] == "note:drag"]
        assert len(note_drag) == 1
        assert note_drag[0]["args"][0]["z_index"] == 4

        # card:updated and note:updated include z_index
        client.put(
            f"/api/cards/{card['id']}",
            json={"pos_x": 150, "pos_y": 160, "z_index": 5},
            headers=_auth(owner_token, owner_sid),
        )
        card_upd = [m for m in ws_collab.get_received() if m["name"] == "card:updated"]
        assert len(card_upd) == 1
        assert card_upd[0]["args"][0]["card"]["z_index"] == 5

        client.put(
            f"/api/notes/{note['id']}",
            json={"pos_x": 180, "pos_y": 190, "z_index": 6},
            headers=_auth(owner_token, owner_sid),
        )
        note_upd = [m for m in ws_collab.get_received() if m["name"] == "note:updated"]
        assert len(note_upd) == 1
        assert note_upd[0]["args"][0]["note"]["z_index"] == 6
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()
