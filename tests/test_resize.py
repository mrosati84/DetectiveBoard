"""Tests for card and note resizing (REST API, validation, sharing, realtime, updates)."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any, cast

import pytest
from flask.testing import FlaskClient

from app import app
from detectiveboard import realtime
from detectiveboard.config import (
    CARD_MAX_HEIGHT,
    CARD_MAX_WIDTH,
    CARD_MIN_HEIGHT,
    CARD_MIN_WIDTH,
    NOTE_MAX_HEIGHT,
    NOTE_MAX_WIDTH,
    NOTE_MIN_HEIGHT,
    NOTE_MIN_WIDTH,
)
from detectiveboard.extensions import socketio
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


def _create_board(client: FlaskClient, token: str, name: str = "Resize Board") -> int:
    res = client.post("/api/boards", json={"name": name}, headers=_headers(token))
    assert res.status_code == 201
    return int(res.get_json()["id"])


def _create_card(
    client: FlaskClient,
    token: str,
    board_id: int,
    title: str = "Evidence Card",
    *,
    as_json: bool = True,
) -> dict[str, Any]:
    if as_json:
        res = client.post(
            f"/api/boards/{board_id}/cards",
            json={"title": title},
            headers=_headers(token),
        )
    else:
        res = client.post(
            f"/api/boards/{board_id}/cards",
            data={"title": title},
            headers=_headers(token),
        )
    assert res.status_code == 201
    return cast("dict[str, Any]", res.get_json())


def _create_note(
    client: FlaskClient,
    token: str,
    board_id: int,
    content: str = "Sticky Note",
) -> dict[str, Any]:
    res = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": content},
        headers=_headers(token),
    )
    assert res.status_code == 201
    return cast("dict[str, Any]", res.get_json())


def _add_collaborator(
    client: FlaskClient, owner_token: str, board_id: int, username: str
) -> None:
    res = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [username]},
        headers=_headers(owner_token),
    )
    assert res.status_code == 201


def _received_by_name(ws_client: object, event_name: str) -> list[dict[str, Any]]:
    received = cast("Any", ws_client).get_received()
    return [msg for msg in received if msg["name"] == event_name]


def _setup_board_pair(
    client: FlaskClient,
    prefix: str,
) -> tuple[int, int, Any, Any]:
    owner_token, owner_id = _register(client, f"{prefix}_owner")
    collab_token, _ = _register(client, f"{prefix}_collab")
    board_id = _create_board(client, owner_token, f"{prefix} Board")
    _add_collaborator(client, owner_token, board_id, f"{prefix}_collab")

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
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
    return board_id, owner_id, ws_owner, ws_collab


# ---------------------------------------------------------------------------
# 1. Default dimensions on newly created cards and notes
# ---------------------------------------------------------------------------


def test_default_dimensions_are_none_for_new_cards_and_notes(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "defaults_user")
    board_id = _create_board(client, token)

    card_json = _create_card(client, token, board_id, "JSON Card", as_json=True)
    card_form = _create_card(client, token, board_id, "Form Card", as_json=False)
    note = _create_note(client, token, board_id, "Default Note")

    assert card_json["width"] is None
    assert card_json["height"] is None
    assert card_form["width"] is None
    assert card_form["height"] is None
    assert note["width"] is None
    assert note["height"] is None


# ---------------------------------------------------------------------------
# 2. Valid dimension persistence (including boundaries & combined updates)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("width", "height"),
    [
        (CARD_MIN_WIDTH, CARD_MIN_HEIGHT),
        (CARD_MAX_WIDTH, CARD_MAX_HEIGHT),
        (320.5, 240.25),
    ],
)
def test_put_card_persists_valid_dimensions(
    client: FlaskClient,
    width: float,
    height: float,
) -> None:
    token, _ = _register(client, "card_bounds")
    board_id = _create_board(client, token)
    card = _create_card(client, token, board_id)

    res = client.put(
        f"/api/cards/{card['id']}",
        json={"width": width, "height": height},
        headers=_headers(token),
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["width"] == float(width)
    assert body["height"] == float(height)

    board_res = client.get(f"/api/boards/{board_id}", headers=_headers(token))
    assert board_res.status_code == 200
    saved = board_res.get_json()["cards"][0]
    assert saved["width"] == float(width)
    assert saved["height"] == float(height)


@pytest.mark.parametrize(
    ("width", "height"),
    [
        (NOTE_MIN_WIDTH, NOTE_MIN_HEIGHT),
        (NOTE_MAX_WIDTH, NOTE_MAX_HEIGHT),
        (275.5, 190.75),
    ],
)
def test_put_note_persists_valid_dimensions(
    client: FlaskClient,
    width: float,
    height: float,
) -> None:
    token, _ = _register(client, "note_bounds")
    board_id = _create_board(client, token)
    note = _create_note(client, token, board_id)

    res = client.put(
        f"/api/notes/{note['id']}",
        json={"width": width, "height": height},
        headers=_headers(token),
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["width"] == float(width)
    assert body["height"] == float(height)

    board_res = client.get(f"/api/boards/{board_id}", headers=_headers(token))
    assert board_res.status_code == 200
    saved = board_res.get_json()["notes"][0]
    assert saved["width"] == float(width)
    assert saved["height"] == float(height)


def test_put_card_and_note_persist_combined_position_and_dimensions(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "combined_user")
    board_id = _create_board(client, token)
    card = _create_card(client, token, board_id)
    note = _create_note(client, token, board_id)

    card_res = client.put(
        f"/api/cards/{card['id']}",
        json={"pos_x": 120.5, "pos_y": 230.25, "width": 410, "height": 315.5},
        headers=_headers(token),
    )
    assert card_res.status_code == 200
    card_body = card_res.get_json()
    assert card_body["pos_x"] == 120.5
    assert card_body["pos_y"] == 230.25
    assert card_body["width"] == 410.0
    assert card_body["height"] == 315.5

    note_res = client.put(
        f"/api/notes/{note['id']}",
        json={"pos_x": 45.0, "pos_y": 88.5, "width": 260, "height": 210.5},
        headers=_headers(token),
    )
    assert note_res.status_code == 200
    note_body = note_res.get_json()
    assert note_body["pos_x"] == 45.0
    assert note_body["pos_y"] == 88.5
    assert note_body["width"] == 260.0
    assert note_body["height"] == 210.5

    board_data = client.get(f"/api/boards/{board_id}", headers=_headers(token)).get_json()
    assert board_data["cards"][0]["pos_x"] == 120.5
    assert board_data["cards"][0]["pos_y"] == 230.25
    assert board_data["cards"][0]["width"] == 410.0
    assert board_data["cards"][0]["height"] == 315.5
    assert board_data["notes"][0]["pos_x"] == 45.0
    assert board_data["notes"][0]["pos_y"] == 88.5
    assert board_data["notes"][0]["width"] == 260.0
    assert board_data["notes"][0]["height"] == 210.5


# ---------------------------------------------------------------------------
# 3. Resetting dimensions to default (null -> None)
# ---------------------------------------------------------------------------


def test_put_card_and_note_accept_null_to_reset_dimensions(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "reset_user")
    board_id = _create_board(client, token)
    card = _create_card(client, token, board_id)
    note = _create_note(client, token, board_id)

    assert (
        client.put(
            f"/api/cards/{card['id']}",
            json={"width": 400, "height": 300},
            headers=_headers(token),
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/notes/{note['id']}",
            json={"width": 300, "height": 250},
            headers=_headers(token),
        ).status_code
        == 200
    )

    # Reset single dimension on card first, verify other dimension stays intact
    card_partial = client.put(
        f"/api/cards/{card['id']}",
        json={"width": None},
        headers=_headers(token),
    )
    assert card_partial.status_code == 200
    assert card_partial.get_json()["width"] is None
    assert card_partial.get_json()["height"] == 300.0

    # Reset both dimensions on card and note
    card_reset = client.put(
        f"/api/cards/{card['id']}",
        json={"width": None, "height": None},
        headers=_headers(token),
    )
    assert card_reset.status_code == 200
    assert card_reset.get_json()["width"] is None
    assert card_reset.get_json()["height"] is None

    note_reset = client.put(
        f"/api/notes/{note['id']}",
        json={"width": None, "height": None},
        headers=_headers(token),
    )
    assert note_reset.status_code == 200
    assert note_reset.get_json()["width"] is None
    assert note_reset.get_json()["height"] is None

    board_data = client.get(f"/api/boards/{board_id}", headers=_headers(token)).get_json()
    assert board_data["cards"][0]["width"] is None
    assert board_data["cards"][0]["height"] is None
    assert board_data["notes"][0]["width"] is None
    assert board_data["notes"][0]["height"] is None


# ---------------------------------------------------------------------------
# 4. Validation errors (HTTP 400)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"width": CARD_MIN_WIDTH - 1},
        {"width": CARD_MAX_WIDTH + 1},
        {"width": 0},
        {"width": -50},
        {"height": CARD_MIN_HEIGHT - 1},
        {"height": CARD_MAX_HEIGHT + 1},
        {"height": 0},
        {"height": -10},
        {"width": True},
        {"width": False},
        {"height": True},
        {"width": "300"},
        {"height": "200"},
        {"width": [300]},
        {"height": {"v": 200}},
    ],
)
def test_put_card_rejects_invalid_dimensions(
    client: FlaskClient,
    payload: dict[str, object],
) -> None:
    token, _ = _register(client, "card_invalid")
    board_id = _create_board(client, token)
    card = _create_card(client, token, board_id)

    # Seed valid dimensions to verify invalid requests do not mutate stored values
    seed = client.put(
        f"/api/cards/{card['id']}",
        json={"width": 300, "height": 220},
        headers=_headers(token),
    )
    assert seed.status_code == 200

    res = client.put(
        f"/api/cards/{card['id']}",
        json=payload,
        headers=_headers(token),
    )
    assert res.status_code == 400
    assert "error" in res.get_json()

    board_data = client.get(f"/api/boards/{board_id}", headers=_headers(token)).get_json()
    assert board_data["cards"][0]["width"] == 300.0
    assert board_data["cards"][0]["height"] == 220.0


@pytest.mark.parametrize(
    "payload",
    [
        {"width": NOTE_MIN_WIDTH - 1},
        {"width": NOTE_MAX_WIDTH + 1},
        {"width": 0},
        {"width": -25},
        {"height": NOTE_MIN_HEIGHT - 1},
        {"height": NOTE_MAX_HEIGHT + 1},
        {"height": 0},
        {"height": -10},
        {"width": True},
        {"width": False},
        {"height": False},
        {"width": "200"},
        {"height": "150"},
        {"width": [200]},
        {"height": {"v": 150}},
    ],
)
def test_put_note_rejects_invalid_dimensions(
    client: FlaskClient,
    payload: dict[str, object],
) -> None:
    token, _ = _register(client, "note_invalid")
    board_id = _create_board(client, token)
    note = _create_note(client, token, board_id)

    seed = client.put(
        f"/api/notes/{note['id']}",
        json={"width": 240, "height": 180},
        headers=_headers(token),
    )
    assert seed.status_code == 200

    res = client.put(
        f"/api/notes/{note['id']}",
        json=payload,
        headers=_headers(token),
    )
    assert res.status_code == 400
    assert "error" in res.get_json()

    board_data = client.get(f"/api/boards/{board_id}", headers=_headers(token)).get_json()
    assert board_data["notes"][0]["width"] == 240.0
    assert board_data["notes"][0]["height"] == 180.0


@pytest.mark.parametrize(
    "raw_json",
    [
        '{"width": NaN}',
        '{"width": Infinity}',
        '{"width": -Infinity}',
        '{"height": NaN}',
        '{"height": Infinity}',
        '{"height": -Infinity}',
    ],
)
def test_put_card_and_note_reject_non_finite_dimensions(
    client: FlaskClient,
    raw_json: str,
) -> None:
    token, _ = _register(client, "nonfinite_user")
    board_id = _create_board(client, token)
    card = _create_card(client, token, board_id)
    note = _create_note(client, token, board_id)

    card_res = client.put(
        f"/api/cards/{card['id']}",
        data=raw_json,
        content_type="application/json",
        headers=_headers(token),
    )
    assert card_res.status_code == 400
    assert "error" in card_res.get_json()

    note_res = client.put(
        f"/api/notes/{note['id']}",
        data=raw_json,
        content_type="application/json",
        headers=_headers(token),
    )
    assert note_res.status_code == 400
    assert "error" in note_res.get_json()


# ---------------------------------------------------------------------------
# 5. Multipart PUT /api/cards/<id> preserves previously saved dimensions
# ---------------------------------------------------------------------------


def test_multipart_put_card_preserves_saved_dimensions(client: FlaskClient) -> None:
    token, _ = _register(client, "multipart_user")
    board_id = _create_board(client, token)
    card = _create_card(client, token, board_id, "Original Title")

    resize_res = client.put(
        f"/api/cards/{card['id']}",
        json={"width": 440, "height": 330},
        headers=_headers(token),
    )
    assert resize_res.status_code == 200

    multipart_res = client.put(
        f"/api/cards/{card['id']}",
        data={
            "title": "Edited Title",
            "description": "Updated witness notes",
        },
        content_type="multipart/form-data",
        headers=_headers(token),
    )
    assert multipart_res.status_code == 200
    body = multipart_res.get_json()
    assert body["title"] == "Edited Title"
    assert body["description"] == "Updated witness notes"
    assert body["width"] == 440.0
    assert body["height"] == 330.0

    board_data = client.get(f"/api/boards/{board_id}", headers=_headers(token)).get_json()
    saved_card = board_data["cards"][0]
    assert saved_card["width"] == 440.0
    assert saved_card["height"] == 330.0


# ---------------------------------------------------------------------------
# 6. GET /api/boards/<id> and GET /api/share/<token> include width & height
# ---------------------------------------------------------------------------


def test_board_and_shared_payloads_include_dimensions(client: FlaskClient) -> None:
    token, _ = _register(client, "share_dim_user")
    board_id = _create_board(client, token, "Shared Resize Case")

    resized_card = _create_card(client, token, board_id, "Resized Card")
    default_card = _create_card(client, token, board_id, "Default Card")
    resized_note = _create_note(client, token, board_id, "Resized Note")
    default_note = _create_note(client, token, board_id, "Default Note")

    assert (
        client.put(
            f"/api/cards/{resized_card['id']}",
            json={"width": 480.5, "height": 360.25},
            headers=_headers(token),
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/notes/{resized_note['id']}",
            json={"width": 310.0, "height": 225.5},
            headers=_headers(token),
        ).status_code
        == 200
    )

    share_res = client.post(
        f"/api/boards/{board_id}/share",
        headers=_headers(token),
    )
    assert share_res.status_code == 200
    share_token = share_res.get_json()["share_token"]

    board_res = client.get(f"/api/boards/{board_id}", headers=_headers(token))
    assert board_res.status_code == 200
    shared_res = client.get(f"/api/share/{share_token}")
    assert shared_res.status_code == 200

    for payload in (board_res.get_json(), shared_res.get_json()):
        cards_by_id = {c["id"]: c for c in payload["cards"]}
        notes_by_id = {n["id"]: n for n in payload["notes"]}

        assert cards_by_id[resized_card["id"]]["width"] == 480.5
        assert cards_by_id[resized_card["id"]]["height"] == 360.25
        assert cards_by_id[default_card["id"]]["width"] is None
        assert cards_by_id[default_card["id"]]["height"] is None

        assert notes_by_id[resized_note["id"]]["width"] == 310.0
        assert notes_by_id[resized_note["id"]]["height"] == 225.5
        assert notes_by_id[default_note["id"]]["width"] is None
        assert notes_by_id[default_note["id"]]["height"] is None


# ---------------------------------------------------------------------------
# 7. Socket.IO card:resize and note:resize
# ---------------------------------------------------------------------------


def test_card_and_note_resize_broadcasts_and_skip_sid(client: FlaskClient) -> None:
    board1, owner_id, ws_owner, ws_collab = _setup_board_pair(client, "rs_bcast")
    other_token, _ = _register(client, "rs_other")
    board2 = _create_board(client, other_token, "Other Board")
    ws_other = socketio.test_client(app, headers=auth_cookie_header(other_token))
    assert ws_other.emit("board:join", {"board_id": board2}, callback=True) == {
        "ok": True,
        "board_id": board2,
    }
    ws_other.get_received()

    try:
        ws_owner.emit(
            "card:resize",
            {
                "board_id": board1,
                "card_id": 42,
                "pos_x": 110.5,
                "pos_y": 220.25,
                "width": 350,
                "height": 275.5,
            },
        )
        card_msgs = _received_by_name(ws_collab, "card:resize")
        assert len(card_msgs) == 1
        assert card_msgs[0]["args"][0] == {
            "board_id": board1,
            "card_id": 42,
            "pos_x": 110.5,
            "pos_y": 220.25,
            "width": 350.0,
            "height": 275.5,
            "user_id": owner_id,
        }
        assert _received_by_name(ws_owner, "card:resize") == []
        assert _received_by_name(ws_other, "card:resize") == []

        ws_owner.emit(
            "note:resize",
            {
                "board_id": board1,
                "note_id": 9,
                "pos_x": 50,
                "pos_y": 60.5,
                "width": 240,
                "height": 180,
            },
        )
        note_msgs = _received_by_name(ws_collab, "note:resize")
        assert len(note_msgs) == 1
        assert note_msgs[0]["args"][0] == {
            "board_id": board1,
            "note_id": 9,
            "pos_x": 50.0,
            "pos_y": 60.5,
            "width": 240.0,
            "height": 180.0,
            "user_id": owner_id,
        }
        assert _received_by_name(ws_owner, "note:resize") == []
        assert _received_by_name(ws_other, "note:resize") == []
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()
        ws_other.disconnect()


def test_card_and_note_resize_ignores_invalid_and_wrong_board_payloads(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [500.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])

    board_id, _, ws_owner, ws_collab = _setup_board_pair(client, "rs_invalid")
    wrong_board_id = board_id + 999

    invalid_card_payloads: list[object] = [
        "not-a-dict",
        {"board_id": wrong_board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": 300, "height": 200},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": CARD_MIN_WIDTH - 1, "height": 200},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": CARD_MAX_WIDTH + 1, "height": 200},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": 300, "height": CARD_MIN_HEIGHT - 1},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": 300, "height": CARD_MAX_HEIGHT + 1},
        {"board_id": board_id, "card_id": 1, "pos_x": math.nan, "pos_y": 20, "width": 300, "height": 200},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": math.inf, "width": 300, "height": 200},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": math.nan, "height": 200},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": 300, "height": -math.inf},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": True, "height": 200},
        {"board_id": board_id, "card_id": 1, "pos_x": 10, "pos_y": 20, "width": "300", "height": 200},
        {"board_id": board_id, "card_id": None, "pos_x": 10, "pos_y": 20, "width": 300, "height": 200},
    ]

    invalid_note_payloads: list[object] = [
        "not-a-dict",
        {"board_id": wrong_board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": 200, "height": 200},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": NOTE_MIN_WIDTH - 1, "height": 200},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": NOTE_MAX_WIDTH + 1, "height": 200},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": 200, "height": NOTE_MIN_HEIGHT - 1},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": 200, "height": NOTE_MAX_HEIGHT + 1},
        {"board_id": board_id, "note_id": 2, "pos_x": math.inf, "pos_y": 20, "width": 200, "height": 200},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": math.nan, "height": 200},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": 200, "height": math.inf},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": False, "height": 200},
        {"board_id": board_id, "note_id": 2, "pos_x": 10, "pos_y": 20, "width": "200", "height": 200},
        {"board_id": board_id, "note_id": None, "pos_x": 10, "pos_y": 20, "width": 200, "height": 200},
    ]

    try:
        for payload in invalid_card_payloads:
            # Advance past throttle interval so each payload tests validation directly
            now[0] += 1.0
            ws_owner.emit("card:resize", payload)
            assert _received_by_name(ws_collab, "card:resize") == []

        for payload in invalid_note_payloads:
            now[0] += 1.0
            ws_owner.emit("note:resize", payload)
            assert _received_by_name(ws_collab, "note:resize") == []
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()


@pytest.mark.parametrize(
    ("event_name", "payload_fn"),
    [
        (
            "card:resize",
            lambda bid, step: {
                "board_id": bid,
                "card_id": 1,
                "pos_x": 100.0,
                "pos_y": 100.0,
                "width": float(200 + step),
                "height": float(150 + step),
            },
        ),
        (
            "note:resize",
            lambda bid, step: {
                "board_id": bid,
                "note_id": 2,
                "pos_x": 80.0,
                "pos_y": 90.0,
                "width": float(180 + step),
                "height": float(160 + step),
            },
        ),
    ],
)
def test_resize_events_are_throttled_per_sid(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
    event_name: str,
    payload_fn: Callable[[int, int], dict[str, object]],
) -> None:
    now = [300.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])
    min_interval = realtime.DEFAULT_DRAG_MIN_INTERVAL

    safe_prefix = event_name.replace(":", "_")
    board_id, _, ws_owner, ws_collab = _setup_board_pair(client, f"rs_rl_{safe_prefix}")
    try:
        # 1. First event is broadcast
        ws_owner.emit(event_name, payload_fn(board_id, 1))
        assert len(_received_by_name(ws_collab, event_name)) == 1

        # 2. Rapid follow-up within throttle interval is dropped
        now[0] += min_interval * 0.5
        ws_owner.emit(event_name, payload_fn(board_id, 2))
        assert _received_by_name(ws_collab, event_name) == []

        # 3. Collaborator's own sid is NOT affected by owner's throttle
        ws_collab.emit(event_name, payload_fn(board_id, 3))
        assert len(_received_by_name(ws_owner, event_name)) == 1

        # 4. Once min_interval has elapsed, owner's next event is broadcast
        now[0] += min_interval
        ws_owner.emit(event_name, payload_fn(board_id, 4))
        assert len(_received_by_name(ws_collab, event_name)) == 1
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()


# ---------------------------------------------------------------------------
# 8. Product update page for resizable-cards-and-notes
# ---------------------------------------------------------------------------


def test_resizable_cards_and_notes_product_update_is_served(
    client: FlaskClient,
) -> None:
    index_res = client.get("/updates/")
    assert index_res.status_code == 200
    index_html = index_res.get_data(as_text=True)
    assert "/updates/resizable-cards-and-notes" in index_html
    assert "Resizable evidence cards and sticky notes" in index_html

    detail_res = client.get("/updates/resizable-cards-and-notes")
    assert detail_res.status_code == 200
    detail_html = detail_res.get_data(as_text=True)
    assert "Resizable evidence cards and sticky notes" in detail_html
