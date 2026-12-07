"""Tests for multi-element drag: batch positions API, realtime items:drag, and Playwright E2E."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from playwright.sync_api import Browser, Page, sync_playwright
from werkzeug.serving import make_server

from app import app
from detectiveboard.config import AUTH_COOKIE_NAME
from detectiveboard.extensions import socketio
from detectiveboard.services.stacking import Z_INDEX_COMPACT_THRESHOLD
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


def _ws_sid(ws_client: object) -> str:
    eio_sid = getattr(ws_client, "eio_sid", None)
    assert isinstance(eio_sid, str) and eio_sid
    sid = socketio.server.manager.sid_from_eio_sid(eio_sid, "/")
    assert isinstance(sid, str) and sid
    return sid


def _received_by_name(ws_client: object, event_name: str) -> list[dict[str, object]]:
    received = ws_client.get_received()  # type: ignore[attr-defined]
    return [msg for msg in received if msg["name"] == event_name]


# ---------------------------------------------------------------------------
# Backend REST batch positions endpoint
# ---------------------------------------------------------------------------


def test_batch_positions_updates_cards_and_notes_atomically(client: FlaskClient) -> None:
    token, _ = _register(client, "batch_owner")
    board_id = client.post(
        "/api/boards", json={"name": "Batch Board"}, headers=_headers(token)
    ).get_json()["id"]

    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "C1", "pos_x": "10", "pos_y": "20"},
        headers=_headers(token),
    ).get_json()
    c2 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "C2", "pos_x": "30", "pos_y": "40"},
        headers=_headers(token),
    ).get_json()
    n1 = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "N1", "pos_x": "50", "pos_y": "60"},
        headers=_headers(token),
    ).get_json()

    res = client.patch(
        f"/api/boards/{board_id}/positions",
        json={
            "cards": [
                {"id": c1["id"], "pos_x": 110.5, "pos_y": 120.5, "z_index": 10},
                {"id": c2["id"], "pos_x": 130, "pos_y": 140, "z_index": 12},
            ],
            "notes": [
                {"id": n1["id"], "pos_x": 150, "pos_y": 160, "z_index": 11},
            ],
        },
        headers=_headers(token),
    )
    assert res.status_code == 200
    body = res.get_json()
    assert len(body["cards"]) == 2
    assert len(body["notes"]) == 1

    board = client.get(f"/api/boards/{board_id}", headers=_headers(token)).get_json()
    cards_by_id = {c["id"]: c for c in board["cards"]}
    notes_by_id = {n["id"]: n for n in board["notes"]}
    assert cards_by_id[c1["id"]]["pos_x"] == 110.5
    assert cards_by_id[c1["id"]]["pos_y"] == 120.5
    assert cards_by_id[c1["id"]]["z_index"] == 10
    assert cards_by_id[c2["id"]]["pos_x"] == 130.0
    assert cards_by_id[c2["id"]]["z_index"] == 12
    assert notes_by_id[n1["id"]]["pos_x"] == 150.0
    assert notes_by_id[n1["id"]]["pos_y"] == 160.0
    assert notes_by_id[n1["id"]]["z_index"] == 11


def test_batch_positions_skips_missing_and_cross_board_items(client: FlaskClient) -> None:
    token, _ = _register(client, "batch_cross")
    board_a = client.post(
        "/api/boards", json={"name": "Board A"}, headers=_headers(token)
    ).get_json()["id"]
    board_b = client.post(
        "/api/boards", json={"name": "Board B"}, headers=_headers(token)
    ).get_json()["id"]

    card_a = client.post(
        f"/api/boards/{board_a}/cards",
        data={"title": "In A", "pos_x": "10", "pos_y": "10"},
        headers=_headers(token),
    ).get_json()
    card_b = client.post(
        f"/api/boards/{board_b}/cards",
        data={"title": "In B", "pos_x": "20", "pos_y": "20"},
        headers=_headers(token),
    ).get_json()

    res = client.patch(
        f"/api/boards/{board_a}/positions",
        json={
            "cards": [
                {"id": card_a["id"], "pos_x": 99, "pos_y": 88},
                {"id": card_b["id"], "pos_x": 500, "pos_y": 500},
                {"id": 999999, "pos_x": 1, "pos_y": 2},
            ],
            "notes": [{"id": 888888, "pos_x": 3, "pos_y": 4}],
        },
        headers=_headers(token),
    )
    assert res.status_code == 200
    body = res.get_json()
    assert [c["id"] for c in body["cards"]] == [card_a["id"]]
    assert body["notes"] == []

    # Board B card must remain untouched
    board_b_data = client.get(f"/api/boards/{board_b}", headers=_headers(token)).get_json()
    assert board_b_data["cards"][0]["pos_x"] == 20.0
    assert board_b_data["cards"][0]["pos_y"] == 20.0


def test_batch_positions_compacts_z_index_when_above_threshold(client: FlaskClient) -> None:
    token, _ = _register(client, "batch_compact")
    board_id = client.post(
        "/api/boards", json={"name": "Compact Board"}, headers=_headers(token)
    ).get_json()["id"]

    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "C1", "pos_x": "10", "pos_y": "10"},
        headers=_headers(token),
    ).get_json()
    n1 = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "N1", "pos_x": "20", "pos_y": "20"},
        headers=_headers(token),
    ).get_json()

    high_z = Z_INDEX_COMPACT_THRESHOLD + 50
    res = client.patch(
        f"/api/boards/{board_id}/positions",
        json={
            "cards": [{"id": c1["id"], "pos_x": 40, "pos_y": 50, "z_index": high_z + 1}],
            "notes": [{"id": n1["id"], "pos_x": 60, "pos_y": 70, "z_index": high_z}],
        },
        headers=_headers(token),
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["notes"][0]["z_index"] == 1
    assert body["cards"][0]["z_index"] == 2


def test_batch_positions_validation_and_auth(client: FlaskClient) -> None:
    owner_token, _ = _register(client, "batch_val_owner")
    stranger_token, _ = _register(client, "batch_val_stranger")
    board_id = client.post(
        "/api/boards", json={"name": "Val Board"}, headers=_headers(owner_token)
    ).get_json()["id"]

    # Empty payload -> 400
    assert (
        client.patch(
            f"/api/boards/{board_id}/positions",
            json={"cards": [], "notes": []},
            headers=_headers(owner_token),
        ).status_code
        == 400
    )
    # Invalid z_index (bool) -> 400
    assert (
        client.patch(
            f"/api/boards/{board_id}/positions",
            json={"cards": [{"id": 1, "pos_x": 10, "pos_y": 20, "z_index": True}]},
            headers=_headers(owner_token),
        ).status_code
        == 400
    )
    # Invalid pos_x (string) -> 400
    assert (
        client.patch(
            f"/api/boards/{board_id}/positions",
            json={"notes": [{"id": 1, "pos_x": "bad", "pos_y": 20}]},
            headers=_headers(owner_token),
        ).status_code
        == 400
    )
    # Unauthorized user -> 404
    assert (
        client.patch(
            f"/api/boards/{board_id}/positions",
            json={"cards": [{"id": 1, "pos_x": 10, "pos_y": 20}]},
            headers=_headers(stranger_token),
        ).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# Realtime Socket.IO events (items:positions and items:drag)
# ---------------------------------------------------------------------------


def test_batch_positions_emits_items_positions_to_collaborator(client: FlaskClient) -> None:
    owner_token, _ = _register(client, "rt_batch_owner")
    collab_token, _ = _register(client, "rt_batch_collab")
    board_id = client.post(
        "/api/boards", json={"name": "RT Batch"}, headers=_headers(owner_token)
    ).get_json()["id"]
    client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["rt_batch_collab"]},
        headers=_headers(owner_token),
    )

    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "C1", "pos_x": "10", "pos_y": "10"},
        headers=_headers(owner_token),
    ).get_json()
    n1 = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "N1", "pos_x": "20", "pos_y": "20"},
        headers=_headers(owner_token),
    ).get_json()

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    try:
        ws_owner.emit("board:join", {"board_id": board_id})
        ws_collab.emit("board:join", {"board_id": board_id})
        ws_owner.get_received()
        ws_collab.get_received()

        res = client.patch(
            f"/api/boards/{board_id}/positions",
            json={
                "cards": [{"id": c1["id"], "pos_x": 200, "pos_y": 210, "z_index": 5}],
                "notes": [{"id": n1["id"], "pos_x": 220, "pos_y": 230, "z_index": 6}],
            },
            headers=_headers(owner_token, sid=_ws_sid(ws_owner)),
        )
        assert res.status_code == 200

        assert _received_by_name(ws_owner, "items:positions") == []
        collab_events = _received_by_name(ws_collab, "items:positions")
        assert len(collab_events) == 1
        payload = collab_events[0]["args"][0]  # type: ignore[index]
        assert payload["board_id"] == board_id
        assert payload["cards"][0]["id"] == c1["id"]
        assert payload["cards"][0]["pos_x"] == 200.0
        assert payload["notes"][0]["id"] == n1["id"]
        assert payload["notes"][0]["pos_y"] == 230.0
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()


def test_items_drag_broadcasts_batch_to_collaborator(client: FlaskClient) -> None:
    owner_token, owner_id = _register(client, "rt_drag_owner")
    collab_token, _ = _register(client, "rt_drag_collab")
    board_id = client.post(
        "/api/boards", json={"name": "RT Drag"}, headers=_headers(owner_token)
    ).get_json()["id"]
    client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["rt_drag_collab"]},
        headers=_headers(owner_token),
    )

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    try:
        ws_owner.emit("board:join", {"board_id": board_id})
        ws_collab.emit("board:join", {"board_id": board_id})
        ws_owner.get_received()
        ws_collab.get_received()

        ws_owner.emit(
            "items:drag",
            {
                "board_id": board_id,
                "cards": [{"id": 10, "pos_x": 150.5, "pos_y": 250.5, "z_index": 7}],
                "notes": [{"id": 20, "pos_x": 300, "pos_y": 400, "z_index": 8}],
            },
        )

        assert _received_by_name(ws_owner, "items:drag") == []
        collab_events = _received_by_name(ws_collab, "items:drag")
        assert len(collab_events) == 1
        payload = collab_events[0]["args"][0]  # type: ignore[index]
        assert payload["board_id"] == board_id
        assert payload["user_id"] == owner_id
        assert payload["cards"] == [{"id": 10, "pos_x": 150.5, "pos_y": 250.5, "z_index": 7}]
        assert payload["notes"] == [{"id": 20, "pos_x": 300.0, "pos_y": 400.0, "z_index": 8}]

        # Wrong board_id is ignored
        ws_owner.emit(
            "items:drag",
            {"board_id": board_id + 999, "cards": [{"id": 10, "pos_x": 1, "pos_y": 2}]},
        )
        assert _received_by_name(ws_collab, "items:drag") == []
    finally:
        ws_owner.disconnect()
        ws_collab.disconnect()


# ---------------------------------------------------------------------------
# Playwright E2E UI tests
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def live_server() -> Iterator[str]:
    server = make_server("127.0.0.1", 0, app)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        try:
            yield b
        finally:
            b.close()


def _seed_multi_drag_board(client: FlaskClient) -> dict[str, Any]:
    token, _ = _register(client, "multi_drag_ui")
    board_id = client.post(
        "/api/boards", json={"name": "Multi Drag Case"}, headers=_headers(token)
    ).get_json()["id"]

    # Create in order: c1 (z=1), n1 (z=2), c2 (z=3), c3 (z=4)
    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card One", "pos_x": "100", "pos_y": "120"},
        headers=_headers(token),
    ).get_json()
    n1 = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Note One", "pos_x": "100", "pos_y": "360"},
        headers=_headers(token),
    ).get_json()
    c2 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card Two", "pos_x": "380", "pos_y": "120"},
        headers=_headers(token),
    ).get_json()
    c3 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card Three", "pos_x": "680", "pos_y": "120"},
        headers=_headers(token),
    ).get_json()

    return {
        "token": token,
        "board_id": board_id,
        "c1": c1,
        "n1": n1,
        "c2": c2,
        "c3": c3,
    }


def _open_board(browser: Browser, base_url: str, seed: dict[str, Any]) -> Page:
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.add_cookies(
        [
            {
                "name": AUTH_COOKIE_NAME,
                "value": seed["token"],
                "url": base_url,
                "httpOnly": True,
                "sameSite": "Lax",
            }
        ]
    )
    page = context.new_page()
    page.goto(f"{base_url}/board", wait_until="networkidle")
    page.click("#menu-toggle")
    page.wait_for_selector(".board-item-name")
    page.click(".board-item-name")
    page.wait_for_selector(".card")
    page.wait_for_selector(".note")
    return page


def _item_center(page: Page, selector: str) -> tuple[float, float]:
    box = page.locator(selector).bounding_box()
    assert box is not None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_multi_drag_moves_selected_cards_and_note_together_and_persists(
    client: FlaskClient, live_server: str, browser: Browser
) -> None:
    seed = _seed_multi_drag_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        c1_sel = f'.card[data-id="{seed["c1"]["id"]}"]'
        c2_sel = f'.card[data-id="{seed["c2"]["id"]}"]'
        c3_sel = f'.card[data-id="{seed["c3"]["id"]}"]'
        n1_sel = f'.note[data-id="{seed["n1"]["id"]}"]'

        # Select c1, n1, c2 with Shift+click (c3 remains unselected and has highest initial z_index=4)
        page.click(c1_sel)
        page.click(n1_sel, modifiers=["Shift"])
        page.click(c2_sel, modifiers=["Shift"])

        assert page.locator(".card.selected").count() == 2
        assert page.locator(".note.selected").count() == 1

        # Intercept batch positions request
        batch_requests: list[str] = []
        page.on(
            "request",
            lambda req: batch_requests.append(req.url)
            if req.method == "PATCH" and "/positions" in req.url
            else None,
        )

        # Drag c1 by (+80, +60)
        cx, cy = _item_center(page, c1_sel)
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 80, cy + 60, steps=6)

        # Mid-drag: all 3 selected elements have .dragging, c3 does not
        assert "dragging" in (page.locator(c1_sel).get_attribute("class") or "")
        assert "dragging" in (page.locator(c2_sel).get_attribute("class") or "")
        assert "dragging" in (page.locator(n1_sel).get_attribute("class") or "")
        assert "dragging" not in (page.locator(c3_sel).get_attribute("class") or "")

        with page.expect_response(
            lambda r: r.request.method == "PATCH" and "/positions" in r.url and r.status == 200
        ):
            page.mouse.up()

        assert len(batch_requests) == 1

        # Selection remains active after multi-drag
        assert page.locator(".card.selected").count() == 2
        assert page.locator(".note.selected").count() == 1

        # Verify persisted positions and relative stacking order (c3 < c1 < n1 < c2)
        board = client.get(
            f"/api/boards/{seed['board_id']}", headers=_headers(seed["token"])
        ).get_json()
        cards_by_id = {c["id"]: c for c in board["cards"]}
        notes_by_id = {n["id"]: n for n in board["notes"]}

        assert cards_by_id[seed["c1"]["id"]]["pos_x"] == pytest.approx(180.0, abs=2.0)
        assert cards_by_id[seed["c1"]["id"]]["pos_y"] == pytest.approx(180.0, abs=2.0)
        assert cards_by_id[seed["c2"]["id"]]["pos_x"] == pytest.approx(460.0, abs=2.0)
        assert cards_by_id[seed["c2"]["id"]]["pos_y"] == pytest.approx(180.0, abs=2.0)
        assert notes_by_id[seed["n1"]["id"]]["pos_x"] == pytest.approx(180.0, abs=2.0)
        assert notes_by_id[seed["n1"]["id"]]["pos_y"] == pytest.approx(420.0, abs=2.0)
        # Unselected c3 did not move
        assert cards_by_id[seed["c3"]["id"]]["pos_x"] == pytest.approx(680.0, abs=1.0)
        assert cards_by_id[seed["c3"]["id"]]["pos_y"] == pytest.approx(120.0, abs=1.0)

        # Group brought above c3 while preserving relative order c1 < n1 < c2
        z_c3 = cards_by_id[seed["c3"]["id"]]["z_index"]
        z_c1 = cards_by_id[seed["c1"]["id"]]["z_index"]
        z_n1 = notes_by_id[seed["n1"]["id"]]["z_index"]
        z_c2 = cards_by_id[seed["c2"]["id"]]["z_index"]
        assert z_c3 < z_c1 < z_n1 < z_c2
    finally:
        page.context.close()


def test_drag_unselected_item_clears_selection_and_moves_only_dragged_item(
    client: FlaskClient, live_server: str, browser: Browser
) -> None:
    seed = _seed_multi_drag_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        c1_sel = f'.card[data-id="{seed["c1"]["id"]}"]'
        n1_sel = f'.note[data-id="{seed["n1"]["id"]}"]'
        c3_sel = f'.card[data-id="{seed["c3"]["id"]}"]'

        page.click(c1_sel)
        page.click(n1_sel, modifiers=["Shift"])
        assert page.locator(".card.selected").count() == 1
        assert page.locator(".note.selected").count() == 1

        cx, cy = _item_center(page, c3_sel)
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 50, cy + 40, steps=5)
        with page.expect_response(
            lambda r: r.request.method == "PUT" and f"/api/cards/{seed['c3']['id']}" in r.url
        ):
            page.mouse.up()

        # Previous selection was cleared
        assert page.locator(".card.selected").count() == 0
        assert page.locator(".note.selected").count() == 0

        board = client.get(
            f"/api/boards/{seed['board_id']}", headers=_headers(seed["token"])
        ).get_json()
        cards_by_id = {c["id"]: c for c in board["cards"]}
        notes_by_id = {n["id"]: n for n in board["notes"]}

        assert cards_by_id[seed["c3"]["id"]]["pos_x"] == pytest.approx(730.0, abs=2.0)
        assert cards_by_id[seed["c3"]["id"]]["pos_y"] == pytest.approx(160.0, abs=2.0)
        assert cards_by_id[seed["c1"]["id"]]["pos_x"] == pytest.approx(100.0, abs=1.0)
        assert notes_by_id[seed["n1"]["id"]]["pos_x"] == pytest.approx(100.0, abs=1.0)
    finally:
        page.context.close()


def test_plain_click_on_item_in_multi_selection_narrows_selection(
    client: FlaskClient, live_server: str, browser: Browser
) -> None:
    seed = _seed_multi_drag_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        c1_sel = f'.card[data-id="{seed["c1"]["id"]}"]'
        n1_sel = f'.note[data-id="{seed["n1"]["id"]}"]'

        page.click(c1_sel)
        page.click(n1_sel, modifiers=["Shift"])
        assert page.locator(".card.selected").count() == 1
        assert page.locator(".note.selected").count() == 1

        # Plain click on c1 narrows selection to just c1
        page.click(c1_sel)
        assert page.locator(".card.selected").count() == 1
        assert page.locator(".note.selected").count() == 0
        assert "selected" in (page.locator(c1_sel).get_attribute("class") or "")

        # Plain click on c1 again (only selected item) deselects it
        page.click(c1_sel)
        assert page.locator(".card.selected").count() == 0
        assert page.locator(".note.selected").count() == 0
    finally:
        page.context.close()
