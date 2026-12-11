"""Comprehensive backend, share, stacking, batch-position, quota, and realtime tests for board symbols."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any, cast

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from werkzeug.test import TestResponse

from app import app
from detectiveboard import realtime
from detectiveboard.config import (
    ALLOWED_SYMBOL_COLORS,
    ALLOWED_SYMBOL_TYPES,
    DEFAULT_SYMBOL_COLOR,
    MAX_BATCH_POSITION_ITEMS,
    SYMBOL_MAX_HEIGHT,
    SYMBOL_MAX_ROTATION,
    SYMBOL_MAX_WIDTH,
    SYMBOL_MIN_HEIGHT,
    SYMBOL_MIN_ROTATION,
    SYMBOL_MIN_WIDTH,
)
from detectiveboard.database import db_session
from detectiveboard.extensions import socketio
from detectiveboard.models import Card, Note, Symbol
from detectiveboard.services.stacking import Z_INDEX_COMPACT_THRESHOLD
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _json(resp: TestResponse) -> dict[str, Any]:
    body = cast("dict[str, Any] | None", resp.get_json())
    assert body is not None, f"expected JSON body, got: {resp.get_data(as_text=True)}"
    return body


def _auth(token: str, sid: str | None = None) -> dict[str, str]:
    extra = {"X-Socket-ID": sid} if sid else None
    return auth_cookie_header(token, extra)


def _register(client: FlaskClient, username: str) -> tuple[str, int]:
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    token = extract_auth_cookie(resp)
    return token, int(_json(resp)["user"]["id"])


def _create_board(client: FlaskClient, token: str, name: str = "Symbol Board") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_auth(token))
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return int(_json(resp)["id"])


def _add_collaborator(
    client: FlaskClient, owner_token: str, board_id: int, username: str
) -> None:
    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [username]},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)


def _create_card(
    client: FlaskClient,
    token: str,
    board_id: int,
    title: str = "Evidence Card",
    *,
    sid: str | None = None,
) -> dict[str, Any]:
    resp = client.post(
        f"/api/boards/{board_id}/cards",
        json={"title": title},
        headers=_auth(token, sid),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return _json(resp)


def _create_note(
    client: FlaskClient,
    token: str,
    board_id: int,
    content: str = "Sticky Note",
    *,
    sid: str | None = None,
) -> dict[str, Any]:
    resp = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": content},
        headers=_auth(token, sid),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return _json(resp)


def _create_symbol(
    client: FlaskClient,
    token: str,
    board_id: int,
    payload: dict[str, object] | None = None,
    *,
    sid: str | None = None,
) -> dict[str, Any]:
    body: dict[str, object] = {"symbol_type": "x"} if payload is None else payload
    resp = client.post(
        f"/api/boards/{board_id}/symbols",
        json=body,
        headers=_auth(token, sid),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return _json(resp)


def _ws_sid(ws_client: object) -> str:
    eio_sid = getattr(ws_client, "eio_sid", None)
    assert isinstance(eio_sid, str) and eio_sid
    sid = cast("Any", socketio).server.manager.sid_from_eio_sid(eio_sid, "/")
    assert isinstance(sid, str) and sid
    return sid


def _received_by_name(ws_client: object, event_name: str) -> list[dict[str, Any]]:
    received = cast("Any", ws_client).get_received()
    return [msg for msg in received if msg["name"] == event_name]


def _setup_board_pair(
    client: FlaskClient,
    prefix: str,
) -> tuple[int, str, int, Any, Any]:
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
    return board_id, owner_token, owner_id, ws_owner, ws_collab


# ---------------------------------------------------------------------------
# 1. CRUD & Defaults
# ---------------------------------------------------------------------------


def test_create_symbol_defaults(client: FlaskClient) -> None:
    token, _ = _register(client, "sym_defaults")
    board_id = _create_board(client, token)

    sym = _create_symbol(client, token, board_id, {"symbol_type": "circle"})
    assert isinstance(sym["id"], int)
    assert sym["symbol_type"] == "circle"
    assert sym["color"] == DEFAULT_SYMBOL_COLOR
    assert sym["color"] == "#d9412e"
    assert sym["pos_x"] == 100.0
    assert sym["pos_y"] == 100.0
    assert sym["width"] is None
    assert sym["height"] is None
    assert sym["rotation"] == 0.0
    assert sym["z_index"] == 1


def test_create_all_allowed_symbol_types_and_colors_with_normalization(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "sym_all_allowed")
    board_id = _create_board(client, token)

    assert len(ALLOWED_SYMBOL_TYPES) == 16
    assert len(ALLOWED_SYMBOL_COLORS) == 5

    colors = sorted(ALLOWED_SYMBOL_COLORS)
    for idx, symbol_type in enumerate(sorted(ALLOWED_SYMBOL_TYPES)):
        color = colors[idx % len(colors)]
        # Mix uppercase and leading/trailing whitespace to verify normalization.
        raw_type = f"  {symbol_type.upper()}  " if idx % 2 == 0 else symbol_type
        raw_color = f"  {color.upper()}  " if idx % 2 == 1 else color
        created = _create_symbol(
            client,
            token,
            board_id,
            {"symbol_type": raw_type, "color": raw_color},
        )
        assert created["symbol_type"] == symbol_type
        assert created["color"] == color

    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    assert len(board_data["symbols"]) == 16
    assert {s["symbol_type"] for s in board_data["symbols"]} == ALLOWED_SYMBOL_TYPES
    assert {s["color"] for s in board_data["symbols"]} == ALLOWED_SYMBOL_COLORS


def test_get_board_returns_symbols_ordered_by_z_index_and_id(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "sym_order")
    board_id = _create_board(client, token)

    s1 = _create_symbol(client, token, board_id, {"symbol_type": "x"})
    s2 = _create_symbol(client, token, board_id, {"symbol_type": "star"})
    s3 = _create_symbol(client, token, board_id, {"symbol_type": "eye"})

    # Tie s2 and s3 on z_index=2, put s1 above at z_index=10
    assert (
        client.put(
            f"/api/symbols/{s1['id']}",
            json={"z_index": 10},
            headers=_auth(token),
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/symbols/{s3['id']}",
            json={"z_index": 2},
            headers=_auth(token),
        ).status_code
        == 200
    )

    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    symbols = board_data["symbols"]
    assert [(s["id"], s["z_index"]) for s in symbols] == [
        (s2["id"], 2),
        (s3["id"], 2),
        (s1["id"], 10),
    ]


@pytest.mark.parametrize("method", ["PUT", "PATCH"])
def test_update_symbol_all_fields_and_reset_dimensions(
    client: FlaskClient,
    method: str,
) -> None:
    token, _ = _register(client, f"sym_upd_{method.lower()}")
    board_id = _create_board(client, token)
    sym = _create_symbol(client, token, board_id, {"symbol_type": "x"})

    update_fn = client.put if method == "PUT" else client.patch
    resp = update_fn(
        f"/api/symbols/{sym['id']}",
        json={
            "symbol_type": "  MAGNIFIER ",
            "color": " #2E8B57 ",
            "pos_x": 245.5,
            "pos_y": 310.25,
            "width": 180.5,
            "height": 160.25,
            "rotation": -45.5,
            "z_index": 9,
        },
        headers=_auth(token),
    )
    assert resp.status_code == 200
    body = _json(resp)
    assert body == {
        "id": sym["id"],
        "symbol_type": "magnifier",
        "color": "#2e8b57",
        "pos_x": 245.5,
        "pos_y": 310.25,
        "width": 180.5,
        "height": 160.25,
        "rotation": -45.5,
        "z_index": 9,
    }

    # Reset width and height to None
    reset_resp = update_fn(
        f"/api/symbols/{sym['id']}",
        json={"width": None, "height": None},
        headers=_auth(token),
    )
    assert reset_resp.status_code == 200
    reset_body = _json(reset_resp)
    assert reset_body["width"] is None
    assert reset_body["height"] is None
    assert reset_body["rotation"] == -45.5

    # Empty update body -> 400
    empty_resp = update_fn(
        f"/api/symbols/{sym['id']}",
        json={},
        headers=_auth(token),
    )
    assert empty_resp.status_code == 400

    # Persisted on GET board
    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    assert board_data["symbols"] == [reset_body]


def test_delete_symbol_and_board_cascade_delete(client: FlaskClient) -> None:
    token, _ = _register(client, "sym_delete")
    board_id = _create_board(client, token)

    s1 = _create_symbol(client, token, board_id, {"symbol_type": "skull"})
    s2 = _create_symbol(client, token, board_id, {"symbol_type": "key"})

    del_resp = client.delete(f"/api/symbols/{s1['id']}", headers=_auth(token))
    assert del_resp.status_code == 200
    assert _json(del_resp) == {"success": True}

    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    assert [s["id"] for s in board_data["symbols"]] == [s2["id"]]

    # Deleting the board cascades and removes remaining symbols from the database
    board_del = client.delete(f"/api/boards/{board_id}", headers=_auth(token))
    assert board_del.status_code == 200

    with db_session() as session:
        remaining = session.execute(
            select(Symbol.id).where(Symbol.board_id == board_id)
        ).all()
        assert remaining == []


# ---------------------------------------------------------------------------
# 2. Validation & Bounds
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"symbol_type": ""},
        {"symbol_type": "   "},
        {"symbol_type": "unknown_shape"},
        {"symbol_type": 123},
        {"symbol_type": None},
        {"symbol_type": "x", "color": "#000000"},
        {"symbol_type": "x", "color": "red"},
        {"symbol_type": "x", "color": ""},
        {"symbol_type": "x", "color": 42},
        {"symbol_type": "x", "width": SYMBOL_MIN_WIDTH - 0.1},
        {"symbol_type": "x", "width": SYMBOL_MAX_WIDTH + 0.1},
        {"symbol_type": "x", "width": 0},
        {"symbol_type": "x", "width": -10},
        {"symbol_type": "x", "width": True},
        {"symbol_type": "x", "width": "100"},
        {"symbol_type": "x", "height": SYMBOL_MIN_HEIGHT - 0.1},
        {"symbol_type": "x", "height": SYMBOL_MAX_HEIGHT + 0.1},
        {"symbol_type": "x", "height": False},
        {"symbol_type": "x", "height": "100"},
        {"symbol_type": "x", "rotation": SYMBOL_MIN_ROTATION - 0.1},
        {"symbol_type": "x", "rotation": SYMBOL_MAX_ROTATION + 0.1},
        {"symbol_type": "x", "rotation": True},
        {"symbol_type": "x", "rotation": False},
        {"symbol_type": "x", "rotation": "45"},
        {"symbol_type": "x", "pos_x": True},
        {"symbol_type": "x", "pos_y": False},
    ],
)
def test_create_symbol_rejects_invalid_payloads(
    client: FlaskClient,
    payload: dict[str, object],
) -> None:
    token, _ = _register(client, "sym_create_invalid")
    board_id = _create_board(client, token)

    resp = client.post(
        f"/api/boards/{board_id}/symbols",
        json=payload,
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert "error" in _json(resp)


@pytest.mark.parametrize(
    "payload",
    [
        {"symbol_type": "invalid"},
        {"symbol_type": ""},
        {"symbol_type": None},
        {"color": "#123456"},
        {"color": ""},
        {"color": None},
        {"width": SYMBOL_MIN_WIDTH - 1},
        {"width": SYMBOL_MAX_WIDTH + 1},
        {"width": True},
        {"width": "80"},
        {"height": SYMBOL_MIN_HEIGHT - 1},
        {"height": SYMBOL_MAX_HEIGHT + 1},
        {"height": False},
        {"height": "80"},
        {"rotation": SYMBOL_MIN_ROTATION - 1},
        {"rotation": SYMBOL_MAX_ROTATION + 1},
        {"rotation": True},
        {"rotation": False},
        {"rotation": "90"},
        {"rotation": None},
        {"pos_x": True},
        {"pos_y": "not-a-number"},
        {"z_index": True},
        {"z_index": 2.5},
        {"z_index": "2"},
        {"z_index": None},
    ],
)
def test_update_symbol_rejects_invalid_payloads(
    client: FlaskClient,
    payload: dict[str, object],
) -> None:
    token, _ = _register(client, "sym_upd_invalid")
    board_id = _create_board(client, token)
    sym = _create_symbol(
        client,
        token,
        board_id,
        {"symbol_type": "arrow", "width": 120, "height": 120, "rotation": 15},
    )

    resp = client.put(
        f"/api/symbols/{sym['id']}",
        json=payload,
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert "error" in _json(resp)

    # Stored symbol remains unchanged
    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    saved = board_data["symbols"][0]
    assert saved["symbol_type"] == "arrow"
    assert saved["width"] == 120.0
    assert saved["height"] == 120.0
    assert saved["rotation"] == 15.0


@pytest.mark.parametrize(
    "raw_json",
    [
        '{"symbol_type": "x", "width": NaN}',
        '{"symbol_type": "x", "width": Infinity}',
        '{"symbol_type": "x", "width": -Infinity}',
        '{"symbol_type": "x", "height": NaN}',
        '{"symbol_type": "x", "height": Infinity}',
        '{"symbol_type": "x", "rotation": NaN}',
        '{"symbol_type": "x", "rotation": Infinity}',
        '{"symbol_type": "x", "rotation": -Infinity}',
        '{"symbol_type": "x", "pos_x": NaN}',
        '{"symbol_type": "x", "pos_x": Infinity}',
        '{"symbol_type": "x", "pos_y": -Infinity}',
    ],
)
def test_create_and_update_symbol_reject_non_finite_numbers(
    client: FlaskClient,
    raw_json: str,
) -> None:
    token, _ = _register(client, "sym_nonfinite")
    board_id = _create_board(client, token)
    sym = _create_symbol(client, token, board_id, {"symbol_type": "pin"})

    create_resp = client.post(
        f"/api/boards/{board_id}/symbols",
        data=raw_json,
        content_type="application/json",
        headers=_auth(token),
    )
    assert create_resp.status_code == 400
    assert "error" in _json(create_resp)

    update_resp = client.put(
        f"/api/symbols/{sym['id']}",
        data=raw_json,
        content_type="application/json",
        headers=_auth(token),
    )
    assert update_resp.status_code == 400
    assert "error" in _json(update_resp)


@pytest.mark.parametrize(
    ("width", "height", "rotation"),
    [
        (SYMBOL_MIN_WIDTH, SYMBOL_MIN_HEIGHT, SYMBOL_MIN_ROTATION),
        (SYMBOL_MAX_WIDTH, SYMBOL_MAX_HEIGHT, SYMBOL_MAX_ROTATION),
        (100.5, 100.25, 0.0),
    ],
)
def test_symbol_accepts_exact_boundary_values(
    client: FlaskClient,
    width: float,
    height: float,
    rotation: float,
) -> None:
    token, _ = _register(client, "sym_bounds_ok")
    board_id = _create_board(client, token)

    sym = _create_symbol(
        client,
        token,
        board_id,
        {
            "symbol_type": "square",
            "width": width,
            "height": height,
            "rotation": rotation,
        },
    )
    assert sym["width"] == width
    assert sym["height"] == height
    assert sym["rotation"] == rotation


# ---------------------------------------------------------------------------
# 3. Quota Enforcement
# ---------------------------------------------------------------------------


def test_symbol_quota_enforced_per_board(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(app.config, "MAX_SYMBOLS_PER_BOARD", 2)

    token, _ = _register(client, "sym_quota")
    board1 = _create_board(client, token, "Board 1")
    board2 = _create_board(client, token, "Board 2")

    s1 = _create_symbol(client, token, board1, {"symbol_type": "x"})
    _create_symbol(client, token, board1, {"symbol_type": "circle"})

    # Third symbol on board 1 is rejected with quota error
    s3 = client.post(
        f"/api/boards/{board1}/symbols",
        json={"symbol_type": "triangle"},
        headers=_auth(token),
    )
    assert s3.status_code == 400
    assert _json(s3) == {"error": "Symbol limit reached (max 2 symbols per board)"}

    # Board 2 has its own independent symbol quota
    assert (
        client.post(
            f"/api/boards/{board2}/symbols",
            json={"symbol_type": "star"},
            headers=_auth(token),
        ).status_code
        == 201
    )

    # Deleting a symbol frees a slot on board 1
    assert (
        client.delete(f"/api/symbols/{s1['id']}", headers=_auth(token)).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/boards/{board1}/symbols",
            json={"symbol_type": "check"},
            headers=_auth(token),
        ).status_code
        == 201
    )


# ---------------------------------------------------------------------------
# 4. Auth & Collaborator Permissions
# ---------------------------------------------------------------------------


def test_symbol_endpoints_require_authentication(client: FlaskClient) -> None:
    token, _ = _register(client, "sym_auth_owner")
    board_id = _create_board(client, token)
    sym = _create_symbol(client, token, board_id, {"symbol_type": "house"})

    assert (
        client.post(
            f"/api/boards/{board_id}/symbols",
            json={"symbol_type": "x"},
        ).status_code
        == 401
    )
    assert (
        client.put(
            f"/api/symbols/{sym['id']}",
            json={"pos_x": 200},
        ).status_code
        == 401
    )
    assert (
        client.patch(
            f"/api/symbols/{sym['id']}",
            json={"pos_x": 200},
        ).status_code
        == 401
    )
    assert client.delete(f"/api/symbols/{sym['id']}").status_code == 401


def test_collaborator_symbols_crud_and_outsider_denied(client: FlaskClient) -> None:
    owner_token, _ = _register(client, "sym_perm_owner")
    collab_token, _ = _register(client, "sym_perm_collab")
    outsider_token, _ = _register(client, "sym_perm_outsider")

    board_id = _create_board(client, owner_token)
    _add_collaborator(client, owner_token, board_id, "sym_perm_collab")

    # Collaborator creates symbol
    created = _create_symbol(
        client,
        collab_token,
        board_id,
        {"symbol_type": "person", "color": "#e8b931", "pos_x": 150, "pos_y": 250},
    )
    sym_id = int(created["id"])

    # Collaborator updates via PUT and PATCH
    put_resp = client.put(
        f"/api/symbols/{sym_id}",
        json={"rotation": 30, "width": 90, "height": 90},
        headers=_auth(collab_token),
    )
    assert put_resp.status_code == 200
    assert _json(put_resp)["rotation"] == 30.0

    patch_resp = client.patch(
        f"/api/symbols/{sym_id}",
        json={"color": "#2a1e14"},
        headers=_auth(collab_token),
    )
    assert patch_resp.status_code == 200
    assert _json(patch_resp)["color"] == "#2a1e14"

    # Collaborator batch-moves symbol
    batch_resp = client.patch(
        f"/api/boards/{board_id}/positions",
        json={"symbols": [{"id": sym_id, "pos_x": 400.0, "pos_y": 450.0, "z_index": 5}]},
        headers=_auth(collab_token),
    )
    assert batch_resp.status_code == 200
    assert _json(batch_resp)["symbols"][0]["pos_x"] == 400.0
    assert _json(batch_resp)["symbols"][0]["z_index"] == 5

    # Outsider gets 404 on create, PUT, PATCH, batch positions, and DELETE
    assert (
        client.post(
            f"/api/boards/{board_id}/symbols",
            json={"symbol_type": "x"},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/symbols/{sym_id}",
            json={"pos_x": 10},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/symbols/{sym_id}",
            json={"pos_x": 10},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/boards/{board_id}/positions",
            json={"symbols": [{"id": sym_id, "pos_x": 10, "pos_y": 10}]},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/symbols/{sym_id}",
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )

    # Collaborator deletes symbol
    del_resp = client.delete(f"/api/symbols/{sym_id}", headers=_auth(collab_token))
    assert del_resp.status_code == 200
    assert _json(del_resp) == {"success": True}


# ---------------------------------------------------------------------------
# 5. Shared Read-Only Board (/api/share/<token>)
# ---------------------------------------------------------------------------


def test_shared_board_returns_symbols_in_z_index_order(client: FlaskClient) -> None:
    token, _ = _register(client, "sym_share")
    board_id = _create_board(client, token, "Shared Symbols Case")

    s1 = _create_symbol(
        client,
        token,
        board_id,
        {
            "symbol_type": "question",
            "color": "#d9412e",
            "pos_x": 110.5,
            "pos_y": 210.25,
            "width": 120.0,
            "height": 140.0,
            "rotation": 22.5,
        },
    )
    s2 = _create_symbol(
        client,
        token,
        board_id,
        {"symbol_type": "exclamation", "color": "#2e8b57"},
    )

    # Move s1 above s2
    assert (
        client.put(
            f"/api/symbols/{s1['id']}",
            json={"z_index": 12},
            headers=_auth(token),
        ).status_code
        == 200
    )

    share_resp = client.post(f"/api/boards/{board_id}/share", headers=_auth(token))
    assert share_resp.status_code == 200
    share_token = cast("str", _json(share_resp)["share_token"])

    shared = _json(client.get(f"/api/share/{share_token}"))
    expected_keys = {
        "id",
        "symbol_type",
        "color",
        "pos_x",
        "pos_y",
        "width",
        "height",
        "rotation",
        "z_index",
    }
    symbols = shared["symbols"]
    assert len(symbols) == 2
    assert [s["id"] for s in symbols] == [s2["id"], s1["id"]]
    for item in symbols:
        assert set(item.keys()) == expected_keys

    assert symbols[0]["symbol_type"] == "exclamation"
    assert symbols[0]["color"] == "#2e8b57"
    assert symbols[0]["width"] is None
    assert symbols[0]["height"] is None
    assert symbols[0]["rotation"] == 0.0
    assert symbols[0]["z_index"] == 2

    assert symbols[1] == {
        "id": s1["id"],
        "symbol_type": "question",
        "color": "#d9412e",
        "pos_x": 110.5,
        "pos_y": 210.25,
        "width": 120.0,
        "height": 140.0,
        "rotation": 22.5,
        "z_index": 12,
    }


# ---------------------------------------------------------------------------
# 6. Unified Z-Index Stacking & Batch Positions
# ---------------------------------------------------------------------------


def test_unified_z_index_allocation_across_cards_notes_and_symbols(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "sym_stack_alloc")
    board1 = _create_board(client, token, "Board 1")
    board2 = _create_board(client, token, "Board 2")

    c1 = _create_card(client, token, board1, "Card 1")
    n1 = _create_note(client, token, board1, "Note 1")
    s1 = _create_symbol(client, token, board1, {"symbol_type": "x"})
    c2 = _create_card(client, token, board1, "Card 2")
    s2 = _create_symbol(client, token, board1, {"symbol_type": "circle"})
    n2 = _create_note(client, token, board1, "Note 2")

    assert c1["z_index"] == 1
    assert n1["z_index"] == 2
    assert s1["z_index"] == 3
    assert c2["z_index"] == 4
    assert s2["z_index"] == 5
    assert n2["z_index"] == 6

    # Independent per board
    b2_sym = _create_symbol(client, token, board2, {"symbol_type": "pin"})
    assert b2_sym["z_index"] == 1


def test_compaction_preserves_order_across_cards_notes_and_symbols(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "sym_stack_compact")
    board_id = _create_board(client, token)

    c1 = _create_card(client, token, board_id, "Card 1")  # z=1
    n1 = _create_note(client, token, board_id, "Note 1")  # z=2
    s1 = _create_symbol(client, token, board_id, {"symbol_type": "x"})  # z=3

    # Pushing s1 past Z_INDEX_COMPACT_THRESHOLD compacts all three to 1..3
    resp = client.put(
        f"/api/symbols/{s1['id']}",
        json={"z_index": Z_INDEX_COMPACT_THRESHOLD + 5},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert _json(resp)["z_index"] == 3

    # Push c1 past threshold: order becomes n1 (2) -> 1, s1 (3) -> 2, c1 -> 3
    resp2 = client.put(
        f"/api/cards/{c1['id']}",
        json={"z_index": Z_INDEX_COMPACT_THRESHOLD + 1},
        headers=_auth(token),
    )
    assert resp2.status_code == 200
    assert _json(resp2)["z_index"] == 3

    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    assert board_data["notes"][0]["z_index"] == 1
    assert board_data["symbols"][0]["z_index"] == 2
    assert board_data["cards"][0]["z_index"] == 3

    # Hitting threshold on symbol creation also compacts first and assigns N + 1
    assert (
        client.put(
            f"/api/notes/{n1['id']}",
            json={"z_index": Z_INDEX_COMPACT_THRESHOLD},
            headers=_auth(token),
        ).status_code
        == 200
    )
    s2 = _create_symbol(client, token, board_id, {"symbol_type": "star"})
    assert s2["z_index"] == 4

    board_after = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    symbols_by_id = {s["id"]: s["z_index"] for s in board_after["symbols"]}
    assert symbols_by_id[s1["id"]] == 1
    assert board_after["cards"][0]["z_index"] == 2
    assert board_after["notes"][0]["z_index"] == 3
    assert symbols_by_id[s2["id"]] == 4


def test_batch_positions_updates_cards_notes_and_symbols_and_isolates_boards(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "sym_batch_pos")
    board_a = _create_board(client, token, "Board A")
    board_b = _create_board(client, token, "Board B")

    card_a = _create_card(client, token, board_a, "Card A")
    note_a = _create_note(client, token, board_a, "Note A")
    sym_a1 = _create_symbol(client, token, board_a, {"symbol_type": "x"})
    sym_a2 = _create_symbol(client, token, board_a, {"symbol_type": "eye"})
    foreign_sym_b = _create_symbol(client, token, board_b, {"symbol_type": "key"})

    resp = client.patch(
        f"/api/boards/{board_a}/positions",
        json={
            "cards": [{"id": card_a["id"], "pos_x": 11.5, "pos_y": 22.5, "z_index": 20}],
            "notes": [{"id": note_a["id"], "pos_x": 33.5, "pos_y": 44.5, "z_index": 21}],
            "symbols": [
                {"id": sym_a1["id"], "pos_x": 55.5, "pos_y": 66.5, "z_index": 22},
                # sym_a2 omits z_index -> keeps existing z_index (4)
                {"id": sym_a2["id"], "pos_x": 77.5, "pos_y": 88.5},
                # Foreign symbol on board B must be ignored
                {"id": foreign_sym_b["id"], "pos_x": 9999.0, "pos_y": 9999.0},
            ],
        },
        headers=_auth(token),
    )
    assert resp.status_code == 200
    body = _json(resp)
    assert len(body["cards"]) == 1
    assert len(body["notes"]) == 1
    assert [s["id"] for s in body["symbols"]] == [sym_a1["id"], sym_a2["id"]]

    syms_by_id = {s["id"]: s for s in body["symbols"]}
    assert syms_by_id[sym_a1["id"]]["pos_x"] == 55.5
    assert syms_by_id[sym_a1["id"]]["pos_y"] == 66.5
    assert syms_by_id[sym_a1["id"]]["z_index"] == 22
    assert syms_by_id[sym_a2["id"]]["pos_x"] == 77.5
    assert syms_by_id[sym_a2["id"]]["pos_y"] == 88.5
    assert syms_by_id[sym_a2["id"]]["z_index"] == 4

    # Verify persistence on board A and untouched foreign symbol on board B
    board_a_data = _json(client.get(f"/api/boards/{board_a}", headers=_auth(token)))
    persisted_syms = {s["id"]: s for s in board_a_data["symbols"]}
    assert persisted_syms[sym_a1["id"]]["pos_x"] == 55.5
    assert persisted_syms[sym_a1["id"]]["z_index"] == 22
    assert persisted_syms[sym_a2["id"]]["pos_x"] == 77.5
    assert persisted_syms[sym_a2["id"]]["z_index"] == 4

    board_b_data = _json(client.get(f"/api/boards/{board_b}", headers=_auth(token)))
    assert board_b_data["symbols"][0]["pos_x"] == 100.0
    assert board_b_data["symbols"][0]["pos_y"] == 100.0


def test_batch_positions_enforces_max_limit_across_cards_notes_and_symbols(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "sym_batch_limit")
    board_id = _create_board(client, token)

    with db_session() as session:
        card = Card(board_id=board_id, title="C", pos_x=0.0, pos_y=0.0, z_index=1)
        note = Note(board_id=board_id, content="N", pos_x=0.0, pos_y=0.0, z_index=2)
        sym = Symbol(
            board_id=board_id,
            symbol_type="x",
            color=DEFAULT_SYMBOL_COLOR,
            pos_x=0.0,
            pos_y=0.0,
            z_index=3,
        )
        session.add_all([card, note, sym])
        session.flush()
        card_id, note_id, sym_id = card.id, note.id, sym.id
        session.commit()

    # Split MAX_BATCH_POSITION_ITEMS + 1 across cards, notes, and symbols
    third = MAX_BATCH_POSITION_ITEMS // 3
    cards_count = third
    notes_count = third
    symbols_count = MAX_BATCH_POSITION_ITEMS - cards_count - notes_count + 1
    assert cards_count + notes_count + symbols_count == MAX_BATCH_POSITION_ITEMS + 1

    resp = client.patch(
        f"/api/boards/{board_id}/positions",
        json={
            "cards": [{"id": card_id, "pos_x": 1.0, "pos_y": 2.0}] * cards_count,
            "notes": [{"id": note_id, "pos_x": 3.0, "pos_y": 4.0}] * notes_count,
            "symbols": [{"id": sym_id, "pos_x": 5.0, "pos_y": 6.0}] * symbols_count,
        },
        headers=_auth(token),
    )
    assert resp.status_code == 400
    body = _json(resp)
    assert str(MAX_BATCH_POSITION_ITEMS) in body["error"]

    # DB must remain untouched
    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_auth(token)))
    assert board_data["cards"][0]["pos_x"] == 0.0
    assert board_data["notes"][0]["pos_x"] == 0.0
    assert board_data["symbols"][0]["pos_x"] == 0.0


# ---------------------------------------------------------------------------
# 7. Realtime Socket.IO Sync
# ---------------------------------------------------------------------------


def test_rest_symbol_mutations_broadcast_and_skip_actor_sid(
    client: FlaskClient,
) -> None:
    board_id, owner_token, _, ws_owner, ws_collab = _setup_board_pair(
        client, "sym_rt_rest"
    )
    owner_sid = _ws_sid(ws_owner)

    try:
        # 1. POST -> symbol:created (skips owner via X-Socket-ID)
        sym = _create_symbol(
            client,
            owner_token,
            board_id,
            {"symbol_type": "arrow", "color": "#2e8b57", "pos_x": 120, "pos_y": 140},
            sid=owner_sid,
        )
        assert _received_by_name(ws_owner, "symbol:created") == []
        created_msgs = _received_by_name(ws_collab, "symbol:created")
        assert len(created_msgs) == 1
        assert created_msgs[0]["args"][0] == {"board_id": board_id, "symbol": sym}

        # 2. PUT -> symbol:updated (skips owner via X-Socket-ID)
        put_resp = client.put(
            f"/api/symbols/{sym['id']}",
            json={"rotation": 45.0, "width": 160.0, "height": 160.0},
            headers=_auth(owner_token, owner_sid),
        )
        assert put_resp.status_code == 200
        updated_put = _json(put_resp)
        assert _received_by_name(ws_owner, "symbol:updated") == []
        upd_msgs = _received_by_name(ws_collab, "symbol:updated")
        assert len(upd_msgs) == 1
        assert upd_msgs[0]["args"][0] == {"board_id": board_id, "symbol": updated_put}

        # 3. PATCH -> symbol:updated (without X-Socket-ID, BOTH receive)
        patch_resp = client.patch(
            f"/api/symbols/{sym['id']}",
            json={"color": "#e8b931"},
            headers=_auth(owner_token),
        )
        assert patch_resp.status_code == 200
        updated_patch = _json(patch_resp)
        assert len(_received_by_name(ws_owner, "symbol:updated")) == 1
        collab_patch_msgs = _received_by_name(ws_collab, "symbol:updated")
        assert len(collab_patch_msgs) == 1
        assert collab_patch_msgs[0]["args"][0] == {
            "board_id": board_id,
            "symbol": updated_patch,
        }

        # 4. PATCH /api/boards/<id>/positions -> items:positions includes symbols
        pos_resp = client.patch(
            f"/api/boards/{board_id}/positions",
            json={
                "symbols": [
                    {"id": sym["id"], "pos_x": 300.0, "pos_y": 350.0, "z_index": 7}
                ]
            },
            headers=_auth(owner_token, owner_sid),
        )
        assert pos_resp.status_code == 200
        pos_body = _json(pos_resp)
        assert _received_by_name(ws_owner, "items:positions") == []
        pos_msgs = _received_by_name(ws_collab, "items:positions")
        assert len(pos_msgs) == 1
        assert pos_msgs[0]["args"][0] == {
            "board_id": board_id,
            "cards": [],
            "notes": [],
            "symbols": pos_body["symbols"],
        }

        # 5. DELETE -> symbol:deleted (skips owner via X-Socket-ID)
        del_resp = client.delete(
            f"/api/symbols/{sym['id']}",
            headers=_auth(owner_token, owner_sid),
        )
        assert del_resp.status_code == 200
        assert _received_by_name(ws_owner, "symbol:deleted") == []
        del_msgs = _received_by_name(ws_collab, "symbol:deleted")
        assert len(del_msgs) == 1
        assert del_msgs[0]["args"][0] == {
            "board_id": board_id,
            "symbol_id": sym["id"],
        }
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()


def test_ephemeral_symbol_drag_resize_rotate_and_items_drag_broadcasts(
    client: FlaskClient,
) -> None:
    board1, _, owner_id, ws_owner, ws_collab = _setup_board_pair(
        client, "sym_rt_eph"
    )
    other_token, _ = _register(client, "sym_rt_other")
    board2 = _create_board(client, other_token, "Other Board")
    ws_other = socketio.test_client(app, headers=auth_cookie_header(other_token))
    assert ws_other.emit("board:join", {"board_id": board2}, callback=True) == {
        "ok": True,
        "board_id": board2,
    }
    ws_other.get_received()

    try:
        # 1. symbol:drag
        ws_owner.emit(
            "symbol:drag",
            {
                "board_id": board1,
                "symbol_id": 11,
                "pos_x": 140.5,
                "pos_y": 260.25,
                "z_index": 5,
            },
        )
        drag_msgs = _received_by_name(ws_collab, "symbol:drag")
        assert len(drag_msgs) == 1
        assert drag_msgs[0]["args"][0] == {
            "board_id": board1,
            "symbol_id": 11,
            "pos_x": 140.5,
            "pos_y": 260.25,
            "z_index": 5,
            "user_id": owner_id,
        }
        assert _received_by_name(ws_owner, "symbol:drag") == []
        assert _received_by_name(ws_other, "symbol:drag") == []

        # 2. symbol:resize
        ws_owner.emit(
            "symbol:resize",
            {
                "board_id": board1,
                "symbol_id": 11,
                "pos_x": 140.5,
                "pos_y": 260.25,
                "width": 200,
                "height": 180.5,
            },
        )
        resize_msgs = _received_by_name(ws_collab, "symbol:resize")
        assert len(resize_msgs) == 1
        assert resize_msgs[0]["args"][0] == {
            "board_id": board1,
            "symbol_id": 11,
            "pos_x": 140.5,
            "pos_y": 260.25,
            "width": 200.0,
            "height": 180.5,
            "user_id": owner_id,
        }
        assert _received_by_name(ws_owner, "symbol:resize") == []
        assert _received_by_name(ws_other, "symbol:resize") == []

        # 3. symbol:rotate
        ws_owner.emit(
            "symbol:rotate",
            {
                "board_id": board1,
                "symbol_id": 11,
                "rotation": -135.5,
            },
        )
        rotate_msgs = _received_by_name(ws_collab, "symbol:rotate")
        assert len(rotate_msgs) == 1
        assert rotate_msgs[0]["args"][0] == {
            "board_id": board1,
            "symbol_id": 11,
            "rotation": -135.5,
            "user_id": owner_id,
        }
        assert _received_by_name(ws_owner, "symbol:rotate") == []
        assert _received_by_name(ws_other, "symbol:rotate") == []

        # 4. items:drag with symbols (alongside cards/notes)
        ws_owner.emit(
            "items:drag",
            {
                "board_id": board1,
                "cards": [{"id": 1, "pos_x": 10, "pos_y": 20}],
                "notes": [],
                "symbols": [{"id": 11, "pos_x": 30.5, "pos_y": 40.25, "z_index": 8}],
            },
        )
        items_msgs = _received_by_name(ws_collab, "items:drag")
        assert len(items_msgs) == 1
        assert items_msgs[0]["args"][0] == {
            "board_id": board1,
            "cards": [{"id": 1, "pos_x": 10.0, "pos_y": 20.0}],
            "notes": [],
            "symbols": [{"id": 11, "pos_x": 30.5, "pos_y": 40.25, "z_index": 8}],
            "user_id": owner_id,
        }
        assert _received_by_name(ws_owner, "items:drag") == []
        assert _received_by_name(ws_other, "items:drag") == []
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()
        ws_other.disconnect()


def test_ephemeral_symbol_events_reject_invalid_and_wrong_board_payloads(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [600.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])

    board_id, _, _, ws_owner, ws_collab = _setup_board_pair(client, "sym_rt_inv")
    wrong_board = board_id + 999

    invalid_drag_payloads: list[object] = [
        "not-a-dict",
        {"board_id": wrong_board, "symbol_id": 1, "pos_x": 10, "pos_y": 20},
        {"board_id": board_id, "symbol_id": None, "pos_x": 10, "pos_y": 20},
        {"board_id": board_id, "symbol_id": True, "pos_x": 10, "pos_y": 20},
        {"board_id": board_id, "symbol_id": 1, "pos_x": math.nan, "pos_y": 20},
        {"board_id": board_id, "symbol_id": 1, "pos_x": 10, "pos_y": math.inf},
        {"board_id": board_id, "symbol_id": 1, "pos_x": True, "pos_y": 20},
    ]

    invalid_resize_payloads: list[object] = [
        "not-a-dict",
        {
            "board_id": wrong_board,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": 100,
            "height": 100,
        },
        {
            "board_id": board_id,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": SYMBOL_MIN_WIDTH - 1,
            "height": 100,
        },
        {
            "board_id": board_id,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": SYMBOL_MAX_WIDTH + 1,
            "height": 100,
        },
        {
            "board_id": board_id,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": 100,
            "height": SYMBOL_MIN_HEIGHT - 1,
        },
        {
            "board_id": board_id,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": 100,
            "height": SYMBOL_MAX_HEIGHT + 1,
        },
        {
            "board_id": board_id,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": math.nan,
            "height": 100,
        },
        {
            "board_id": board_id,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": 100,
            "height": -math.inf,
        },
        {
            "board_id": board_id,
            "symbol_id": 1,
            "pos_x": 10,
            "pos_y": 20,
            "width": True,
            "height": 100,
        },
    ]

    invalid_rotate_payloads: list[object] = [
        "not-a-dict",
        {"board_id": wrong_board, "symbol_id": 1, "rotation": 45},
        {"board_id": board_id, "symbol_id": None, "rotation": 45},
        {"board_id": board_id, "symbol_id": 1, "rotation": SYMBOL_MIN_ROTATION - 1},
        {"board_id": board_id, "symbol_id": 1, "rotation": SYMBOL_MAX_ROTATION + 1},
        {"board_id": board_id, "symbol_id": 1, "rotation": math.nan},
        {"board_id": board_id, "symbol_id": 1, "rotation": math.inf},
        {"board_id": board_id, "symbol_id": 1, "rotation": True},
        {"board_id": board_id, "symbol_id": 1, "rotation": "45"},
    ]

    invalid_items_drag_payloads: list[object] = [
        {
            "board_id": wrong_board,
            "symbols": [{"id": 1, "pos_x": 10, "pos_y": 20}],
        },
        {
            "board_id": board_id,
            "symbols": [{"id": 1, "pos_x": math.nan, "pos_y": 20}],
        },
        {
            "board_id": board_id,
            "symbols": [
                {"id": i, "pos_x": 10, "pos_y": 20}
                for i in range(realtime.MAX_ITEMS_DRAG_COUNT + 1)
            ],
        },
    ]

    try:
        for payload in invalid_drag_payloads:
            now[0] += 1.0
            ws_owner.emit("symbol:drag", payload)
            assert _received_by_name(ws_collab, "symbol:drag") == []

        for payload in invalid_resize_payloads:
            now[0] += 1.0
            ws_owner.emit("symbol:resize", payload)
            assert _received_by_name(ws_collab, "symbol:resize") == []

        for payload in invalid_rotate_payloads:
            now[0] += 1.0
            ws_owner.emit("symbol:rotate", payload)
            assert _received_by_name(ws_collab, "symbol:rotate") == []

        for payload in invalid_items_drag_payloads:
            now[0] += 1.0
            ws_owner.emit("items:drag", payload)
            assert _received_by_name(ws_collab, "items:drag") == []
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()


@pytest.mark.parametrize(
    ("event_name", "payload_fn"),
    [
        (
            "symbol:drag",
            lambda bid, step: {
                "board_id": bid,
                "symbol_id": 1,
                "pos_x": float(100 + step),
                "pos_y": float(100 + step),
            },
        ),
        (
            "symbol:resize",
            lambda bid, step: {
                "board_id": bid,
                "symbol_id": 1,
                "pos_x": 100.0,
                "pos_y": 100.0,
                "width": float(120 + step),
                "height": float(120 + step),
            },
        ),
        (
            "symbol:rotate",
            lambda bid, step: {
                "board_id": bid,
                "symbol_id": 1,
                "rotation": float(step * 10),
            },
        ),
    ],
)
def test_symbol_ephemeral_events_are_throttled_per_sid(
    client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
    event_name: str,
    payload_fn: Callable[[int, int], dict[str, object]],
) -> None:
    now = [400.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])
    min_interval = realtime.DEFAULT_DRAG_MIN_INTERVAL

    safe_prefix = event_name.replace(":", "_")
    board_id, _, _, ws_owner, ws_collab = _setup_board_pair(
        client, f"sym_rl_{safe_prefix}"
    )
    try:
        ws_owner.emit(event_name, payload_fn(board_id, 1))
        assert len(_received_by_name(ws_collab, event_name)) == 1

        # Rapid follow-up within throttle interval is dropped
        now[0] += min_interval * 0.5
        ws_owner.emit(event_name, payload_fn(board_id, 2))
        assert _received_by_name(ws_collab, event_name) == []

        # Collaborator's own sid is independent
        ws_collab.emit(event_name, payload_fn(board_id, 3))
        assert len(_received_by_name(ws_owner, event_name)) == 1

        # Once min_interval has elapsed, owner's next event is broadcast
        now[0] += min_interval
        ws_owner.emit(event_name, payload_fn(board_id, 4))
        assert len(_received_by_name(ws_collab, event_name)) == 1
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()
