"""Tests for server-side Socket.IO ephemeral event throttling and payload caps."""

from __future__ import annotations

import pytest
from flask.testing import FlaskClient

from app import app
from detectiveboard import realtime
from detectiveboard.extensions import socketio


def _register(client: FlaskClient, username: str) -> tuple[str, int]:
    res = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert res.status_code == 201
    token = res.get_json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return token, me.get_json()["id"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_board(client: FlaskClient, token: str, name: str = "Rate Limit Board") -> int:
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
    eio_sid = getattr(ws_client, "eio_sid", None)
    assert isinstance(eio_sid, str) and eio_sid
    sid = socketio.server.manager.sid_from_eio_sid(eio_sid, "/")
    assert isinstance(sid, str) and sid
    return sid


def _received_by_name(ws_client: object, event_name: str) -> list[dict[str, object]]:
    received = ws_client.get_received()  # type: ignore[attr-defined]
    return [msg for msg in received if msg["name"] == event_name]


def _setup_board_pair(
    client: FlaskClient,
    prefix: str,
) -> tuple[int, object, object]:
    owner_token, _ = _register(client, f"{prefix}_owner")
    collab_token, _ = _register(client, f"{prefix}_collab")
    board_id = _create_board(client, owner_token, f"{prefix} Board")
    _add_collaborator(client, owner_token, board_id, f"{prefix}_collab")

    ws_owner = socketio.test_client(app, auth={"token": owner_token})
    ws_collab = socketio.test_client(app, auth={"token": collab_token})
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
    return board_id, ws_owner, ws_collab


@pytest.mark.parametrize(
    ("event_name", "payload_fn", "min_interval"),
    [
        (
            "cursor:move",
            lambda bid, step: {"board_id": bid, "x": float(step), "y": float(step)},
            realtime.DEFAULT_CURSOR_MIN_INTERVAL,
        ),
        (
            "card:drag",
            lambda bid, step: {
                "board_id": bid,
                "card_id": 1,
                "pos_x": float(step),
                "pos_y": float(step),
            },
            realtime.DEFAULT_DRAG_MIN_INTERVAL,
        ),
        (
            "note:drag",
            lambda bid, step: {
                "board_id": bid,
                "note_id": 2,
                "pos_x": float(step),
                "pos_y": float(step),
            },
            realtime.DEFAULT_DRAG_MIN_INTERVAL,
        ),
        (
            "items:drag",
            lambda bid, step: {
                "board_id": bid,
                "cards": [{"id": 1, "pos_x": float(step), "pos_y": float(step)}],
                "notes": [],
            },
            realtime.DEFAULT_DRAG_MIN_INTERVAL,
        ),
    ],
)
def test_ephemeral_event_throttling_per_sid(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
    event_name: str,
    payload_fn: object,
    min_interval: float,
) -> None:
    now = [100.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])

    safe_prefix = event_name.replace(":", "_")
    board_id, ws_owner, ws_collab = _setup_board_pair(client, f"rl_{safe_prefix}")
    try:
        # 1. First event is broadcast
        ws_owner.emit(event_name, payload_fn(board_id, 1))  # type: ignore[operator,attr-defined]
        assert len(_received_by_name(ws_collab, event_name)) == 1

        # 2. Rapid follow-up within min_interval is dropped
        now[0] += min_interval * 0.5
        ws_owner.emit(event_name, payload_fn(board_id, 2))  # type: ignore[operator,attr-defined]
        assert _received_by_name(ws_collab, event_name) == []

        # 3. Another sid is NOT affected by owner's throttle
        ws_collab.emit(event_name, payload_fn(board_id, 3))  # type: ignore[operator,attr-defined]
        assert len(_received_by_name(ws_owner, event_name)) == 1

        # 4. Once min_interval has elapsed, owner's next event is broadcast
        now[0] += min_interval
        ws_owner.emit(event_name, payload_fn(board_id, 4))  # type: ignore[operator,attr-defined]
        assert len(_received_by_name(ws_collab, event_name)) == 1
    finally:
        ws_owner.disconnect()  # type: ignore[attr-defined]
        ws_collab.disconnect()  # type: ignore[attr-defined]


def test_throttle_buckets_are_independent_per_event(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [200.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])

    board_id, ws_owner, ws_collab = _setup_board_pair(client, "rl_indep")
    try:
        ws_owner.emit("cursor:move", {"board_id": board_id, "x": 10, "y": 20})  # type: ignore[attr-defined]
        ws_owner.emit("card:drag", {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20})  # type: ignore[attr-defined]
        ws_owner.emit("note:drag", {"board_id": board_id, "note_id": 2, "pos_x": 30, "pos_y": 40})  # type: ignore[attr-defined]
        ws_owner.emit(  # type: ignore[attr-defined]
            "items:drag",
            {"board_id": board_id, "cards": [{"id": 1, "pos_x": 1, "pos_y": 2}], "notes": []},
        )

        received = ws_collab.get_received()  # type: ignore[attr-defined]
        names = [msg["name"] for msg in received]
        assert names == ["cursor:move", "card:drag", "note:drag", "items:drag"]
    finally:
        ws_owner.disconnect()  # type: ignore[attr-defined]
        ws_collab.disconnect()  # type: ignore[attr-defined]


def test_items_drag_max_item_count_cap(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(app.config, "REALTIME_DRAG_MIN_INTERVAL", 0)
    monkeypatch.setitem(app.config, "REALTIME_MAX_DRAG_ITEMS", 5)

    board_id, ws_owner, ws_collab = _setup_board_pair(client, "rl_cap")
    try:
        # Combined cards + notes == 5 (at cap) -> accepted
        ws_owner.emit(  # type: ignore[attr-defined]
            "items:drag",
            {
                "board_id": board_id,
                "cards": [{"id": i, "pos_x": float(i), "pos_y": 0.0} for i in range(3)],
                "notes": [{"id": i, "pos_x": float(i), "pos_y": 1.0} for i in range(2)],
            },
        )
        msgs = _received_by_name(ws_collab, "items:drag")
        assert len(msgs) == 1
        assert len(msgs[0]["args"][0]["cards"]) == 3  # type: ignore[index]
        assert len(msgs[0]["args"][0]["notes"]) == 2  # type: ignore[index]

        # Combined cards + notes == 6 (over cap) -> dropped
        ws_owner.emit(  # type: ignore[attr-defined]
            "items:drag",
            {
                "board_id": board_id,
                "cards": [{"id": i, "pos_x": float(i), "pos_y": 0.0} for i in range(4)],
                "notes": [{"id": i, "pos_x": float(i), "pos_y": 1.0} for i in range(2)],
            },
        )
        assert _received_by_name(ws_collab, "items:drag") == []

        # Default cap (100) also drops >100 items
        monkeypatch.delitem(app.config, "REALTIME_MAX_DRAG_ITEMS")
        ws_owner.emit(  # type: ignore[attr-defined]
            "items:drag",
            {
                "board_id": board_id,
                "cards": [
                    {"id": i, "pos_x": float(i), "pos_y": 0.0}
                    for i in range(realtime.MAX_ITEMS_DRAG_COUNT + 1)
                ],
                "notes": [],
            },
        )
        assert _received_by_name(ws_collab, "items:drag") == []
    finally:
        ws_owner.disconnect()  # type: ignore[attr-defined]
        ws_collab.disconnect()  # type: ignore[attr-defined]


def test_disconnect_cleans_up_throttle_state(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [300.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])

    board_id, ws_owner, ws_collab = _setup_board_pair(client, "rl_cleanup")
    owner_sid = _ws_sid(ws_owner)
    collab_sid = _ws_sid(ws_collab)
    try:
        ws_owner.emit("cursor:move", {"board_id": board_id, "x": 1, "y": 2})  # type: ignore[attr-defined]
        ws_owner.emit("card:drag", {"board_id": board_id, "card_id": 1, "pos_x": 1, "pos_y": 2})  # type: ignore[attr-defined]
        ws_collab.emit("cursor:move", {"board_id": board_id, "x": 3, "y": 4})  # type: ignore[attr-defined]

        assert (owner_sid, "cursor:move") in realtime._last_event_ts
        assert (owner_sid, "card:drag") in realtime._last_event_ts
        assert (collab_sid, "cursor:move") in realtime._last_event_ts

        ws_owner.disconnect()  # type: ignore[attr-defined]
        assert not any(k[0] == owner_sid for k in realtime._last_event_ts)
        assert (collab_sid, "cursor:move") in realtime._last_event_ts
    finally:
        if ws_owner.is_connected():  # type: ignore[attr-defined]
            ws_owner.disconnect()  # type: ignore[attr-defined]
        ws_collab.disconnect()  # type: ignore[attr-defined]
        assert not any(k[0] == collab_sid for k in realtime._last_event_ts)
