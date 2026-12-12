"""Automated headless Chromium UI end-to-end tests for hand-drawn board symbols."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, sync_playwright
from werkzeug.serving import make_server

from app import app
from detectiveboard.config import AUTH_COOKIE_NAME
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _create_user_and_board(client: Any, *, board_name: str = "Symbols Case") -> dict[str, Any]:
    """Register a test user, create a board, and return auth helpers + board id."""
    reg_res = client.post(
        "/api/auth/register",
        json={"username": "detective_symbols", "password": "password123"},
    )
    assert reg_res.status_code == 201, reg_res.get_json()
    token = extract_auth_cookie(reg_res)
    headers = auth_cookie_header(token)

    board_res = client.post(
        "/api/boards",
        json={"name": board_name},
        headers=headers,
    )
    assert board_res.status_code == 201, board_res.get_json()
    board_id = board_res.get_json()["id"]
    return {
        "token": token,
        "headers": headers,
        "board_id": board_id,
    }


def _create_card(
    client: Any,
    seed: dict[str, Any],
    *,
    title: str = "Evidence Card",
    description: str = "Key clue",
    pos_x: float = 260,
    pos_y: float = 200,
) -> dict[str, Any]:
    res = client.post(
        f"/api/boards/{seed['board_id']}/cards",
        data={
            "title": title,
            "description": description,
            "pos_x": str(pos_x),
            "pos_y": str(pos_y),
        },
        headers=seed["headers"],
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def _create_symbol(
    client: Any,
    seed: dict[str, Any],
    *,
    symbol_type: str = "square",
    color: str = "#d9412e",
    pos_x: float = 240,
    pos_y: float = 180,
    width: float = 120,
    height: float = 120,
    rotation: float = 0,
    z_index: int | None = None,
) -> dict[str, Any]:
    res = client.post(
        f"/api/boards/{seed['board_id']}/symbols",
        json={
            "symbol_type": symbol_type,
            "color": color,
            "pos_x": pos_x,
            "pos_y": pos_y,
            "width": width,
            "height": height,
            "rotation": rotation,
        },
        headers=seed["headers"],
    )
    assert res.status_code == 201, res.get_json()
    symbol = res.get_json()
    if z_index is not None:
        upd = client.put(
            f"/api/symbols/{symbol['id']}",
            json={"z_index": z_index},
            headers=seed["headers"],
        )
        assert upd.status_code == 200, upd.get_json()
        symbol = upd.get_json()
    return symbol


def _get_board_payload(client: Any, seed: dict[str, Any]) -> dict[str, Any]:
    res = client.get(f"/api/boards/{seed['board_id']}", headers=seed["headers"])
    assert res.status_code == 200, res.get_json()
    return res.get_json()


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


def _open_editor_page(
    browser: Browser,
    base_url: str,
    seed: dict[str, Any],
    *,
    wait_selector: str | None = None,
) -> tuple[Page, list[Any]]:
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
    page_errors: list[Any] = []
    page.on("pageerror", lambda err: page_errors.append(err))

    page.goto(f"{base_url}/board", wait_until="networkidle")
    page.click("#menu-toggle")
    page.wait_for_selector(".board-item-name")
    page.click(".board-item-name")
    page.wait_for_selector("#toolbar", state="visible")
    # Close the left boards menu if it remains open so it does not cover the canvas
    if page.evaluate("document.getElementById('menu').classList.contains('open')"):
        page.click("#menu-toggle")
    if wait_selector:
        page.wait_for_selector(wait_selector)
    return page, page_errors


def _open_shared_page(
    browser: Browser,
    base_url: str,
    share_token: str,
    *,
    wait_selector: str = ".symbol.symbol-readonly",
) -> tuple[Page, list[Any]]:
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page_errors: list[Any] = []
    page.on("pageerror", lambda err: page_errors.append(err))

    page.goto(f"{base_url}/share/{share_token}", wait_until="networkidle")
    page.wait_for_selector(wait_selector)
    return page, page_errors


def _get_symbol_stroke_point(
    page: Page, symbol_id: int, *, fraction: float = 0.12
) -> dict[str, float]:
    """Return viewport (x, y) directly on the symbol's SVG hit-stroke path."""
    return page.evaluate(
        """({ symbolId, fraction }) => {
            const path = document.querySelector(
                `.symbol[data-id='${symbolId}'] .symbol-hit-layer path`
            );
            if (!path) throw new Error(`Missing hit path for symbol ${symbolId}`);
            const len = path.getTotalLength();
            const pt = path.getPointAtLength(len * fraction);
            const ctm = path.getScreenCTM();
            if (!ctm) throw new Error('Missing screen CTM');
            const screenPt = new DOMPoint(pt.x, pt.y).matrixTransform(ctm);
            return { x: screenPt.x, y: screenPt.y };
        }""",
        {"symbolId": symbol_id, "fraction": fraction},
    )


def test_popover_creation_and_color_persistence(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    page, page_errors = _open_editor_page(browser, live_server, seed)
    try:
        # 1. Open popover and verify color swatches + 16 symbols across 2 groups
        page.click("#add-symbol-btn")
        popover = page.locator("#symbol-picker-popover")
        assert popover.evaluate("el => el.classList.contains('open')") is True
        assert popover.get_attribute("aria-hidden") == "false"
        assert page.locator("#symbol-picker-colors .symbol-color-dot").count() == 5
        assert page.locator("#symbol-picker-grid .symbol-picker-group").count() == 2
        assert page.locator("#symbol-picker-grid .symbol-picker-btn").count() == 16

        # 2. Choose Forest Green (#2e8b57) and click 'circle'
        green_dot = page.locator("#symbol-picker-colors .symbol-color-dot[data-color='#2e8b57']")
        green_dot.click()
        assert green_dot.evaluate("el => el.classList.contains('active')") is True

        with page.expect_response(
            lambda r: r.url.endswith(f"/api/boards/{seed['board_id']}/symbols")
            and r.request.method == "POST"
        ) as resp_info:
            page.locator("#symbol-picker-grid .symbol-picker-btn[data-symbol-type='circle']").click()
        assert resp_info.value.status == 201

        sym_el = page.locator("#canvas .symbol[data-symbol-type='circle']")
        sym_el.wait_for(state="attached")
        assert sym_el.count() == 1
        assert sym_el.evaluate("el => el.classList.contains('selected')") is True
        assert sym_el.evaluate("el => getComputedStyle(el).color") == "rgb(46, 139, 87)"
        assert popover.evaluate("el => el.classList.contains('open')") is False

        # 3. Verify persisted on backend via GET /api/boards/<id>
        board_data = _get_board_payload(client, seed)
        assert len(board_data["symbols"]) == 1
        persisted = board_data["symbols"][0]
        assert persisted["symbol_type"] == "circle"
        assert persisted["color"].lower() == "#2e8b57"

        # 4. Re-open popover and verify #2e8b57 is still active
        page.click("#add-symbol-btn")
        assert popover.evaluate("el => el.classList.contains('open')") is True
        assert green_dot.evaluate("el => el.classList.contains('active')") is True
        assert green_dot.get_attribute("aria-pressed") == "true"

        assert page_errors == []
    finally:
        page.context.close()


def test_selection_bar_inline_recolor_and_non_connectability(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    sym1 = _create_symbol(client, seed, symbol_type="star", color="#d9412e", pos_x=260, pos_y=200)
    sym2 = _create_symbol(client, seed, symbol_type="circle", color="#2a1e14", pos_x=480, pos_y=200)
    page, page_errors = _open_editor_page(browser, live_server, seed, wait_selector=".symbol")
    try:
        # Select first symbol via its stroke
        pt1 = _get_symbol_stroke_point(page, sym1["id"], fraction=0.1)
        page.mouse.click(pt1["x"], pt1["y"])

        sym1_el = page.locator(f".symbol[data-id='{sym1['id']}']")
        assert sym1_el.evaluate("el => el.classList.contains('selected')") is True

        # Selection bar shows 5 color dots and hides edit/connect/disconnect
        selection_bar = page.locator("#selection-bar")
        assert selection_bar.evaluate("el => el.classList.contains('visible')") is True
        page.locator("#selection-symbol-colors").wait_for(state="visible")
        assert page.locator("#selection-symbol-colors .symbol-color-dot").count() == 5
        assert page.locator("#edit-selected-btn").is_visible() is False
        assert page.locator("#connect-btn").is_visible() is False
        assert page.locator("#disconnect-btn").is_visible() is False

        # Click Ochre Yellow (#e8b931) to recolor immediately and persist
        with page.expect_response(
            lambda r: r.url.endswith(f"/api/symbols/{sym1['id']}")
            and r.request.method == "PUT"
        ) as resp_info:
            page.locator(
                "#selection-symbol-colors .symbol-color-dot[data-color='#e8b931']"
            ).click()
        assert resp_info.value.status == 200

        assert sym1_el.evaluate("el => getComputedStyle(el).color") == "rgb(232, 185, 49)"
        board_data = _get_board_payload(client, seed)
        persisted = next(s for s in board_data["symbols"] if s["id"] == sym1["id"])
        assert persisted["color"].lower() == "#e8b931"

        # Shift+select second symbol -> still non-connectable (connect/disconnect remain hidden)
        pt2 = _get_symbol_stroke_point(page, sym2["id"], fraction=0.1)
        page.keyboard.down("Shift")
        try:
            page.mouse.click(pt2["x"], pt2["y"])
        finally:
            page.keyboard.up("Shift")
        assert page.locator(f".symbol[data-id='{sym2['id']}']").evaluate(
            "el => el.classList.contains('selected')"
        ) is True
        assert page.locator("#connect-btn").is_visible() is False
        assert page.locator("#disconnect-btn").is_visible() is False
        assert page.locator("#edit-selected-btn").is_visible() is False

        assert page_errors == []
    finally:
        page.context.close()


def test_proportional_and_shift_free_corner_resizing(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    sym = _create_symbol(
        client, seed, symbol_type="square", color="#d9412e", pos_x=300, pos_y=200, width=120, height=120
    )
    page, page_errors = _open_editor_page(browser, live_server, seed, wait_selector=".symbol")
    try:
        # Select symbol
        pt = _get_symbol_stroke_point(page, sym["id"], fraction=0.12)
        page.mouse.click(pt["x"], pt["y"])
        sym_el = page.locator(f".symbol[data-id='{sym['id']}']")
        assert sym_el.evaluate("el => el.classList.contains('selected')") is True

        # 1. Drag .resize-se WITHOUT Shift (anisotropic pointer delta -> proportional 1:1 resize)
        se_handle = sym_el.locator(".resize-se")
        box = se_handle.bounding_box()
        assert box is not None
        hx = box["x"] + box["width"] / 2
        hy = box["y"] + box["height"] / 2

        with page.expect_response(
            lambda r: r.url.endswith(f"/api/symbols/{sym['id']}")
            and r.request.method == "PUT"
        ) as resp_prop:
            page.mouse.move(hx, hy)
            page.mouse.down(button="left")
            page.mouse.move(hx + 80, hy + 15, steps=5)
            page.mouse.up(button="left")
        assert resp_prop.value.status == 200

        board_after_prop = _get_board_payload(client, seed)
        s_prop = board_after_prop["symbols"][0]
        assert s_prop["width"] > 150
        assert abs(s_prop["width"] - s_prop["height"]) <= 1

        # 2. Drag .resize-se WITH Shift (independent width/height)
        box2 = se_handle.bounding_box()
        assert box2 is not None
        hx2 = box2["x"] + box2["width"] / 2
        hy2 = box2["y"] + box2["height"] / 2

        page.keyboard.down("Shift")
        try:
            with page.expect_response(
                lambda r: r.url.endswith(f"/api/symbols/{sym['id']}")
                and r.request.method == "PUT"
            ) as resp_free:
                page.mouse.move(hx2, hy2)
                page.mouse.down(button="left")
                page.mouse.move(hx2 + 90, hy2 - 60, steps=5)
                page.mouse.up(button="left")
            assert resp_free.value.status == 200
        finally:
            page.keyboard.up("Shift")

        board_after_free = _get_board_payload(client, seed)
        s_free = board_after_free["symbols"][0]
        assert abs(s_free["width"] - s_free["height"]) > 15

        assert page_errors == []
    finally:
        page.context.close()


def test_rotation_handle_free_and_shift_snap(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    sym = _create_symbol(
        client, seed, symbol_type="arrow", color="#2a1e14", pos_x=420, pos_y=260, width=120, height=120
    )
    page, page_errors = _open_editor_page(browser, live_server, seed, wait_selector=".symbol")
    try:
        # Select symbol so .rotate-handle is visible and pointer-events: auto
        pt = _get_symbol_stroke_point(page, sym["id"], fraction=0.25)
        page.mouse.click(pt["x"], pt["y"])
        sym_el = page.locator(f".symbol[data-id='{sym['id']}']")
        assert sym_el.evaluate("el => el.classList.contains('selected')") is True

        sym_box = sym_el.bounding_box()
        assert sym_box is not None
        cx = sym_box["x"] + sym_box["width"] / 2
        cy = sym_box["y"] + sym_box["height"] / 2

        rotate_handle = sym_el.locator(".rotate-handle")
        h_box = rotate_handle.bounding_box()
        assert h_box is not None
        hx = h_box["x"] + h_box["width"] / 2
        hy = h_box["y"] + h_box["height"] / 2

        # 1. Free rotation without Shift -> non-zero rotation in DOM & backend
        with page.expect_response(
            lambda r: r.url.endswith(f"/api/symbols/{sym['id']}")
            and r.request.method == "PUT"
        ) as resp_free:
            page.mouse.move(hx, hy)
            page.mouse.down(button="left")
            # Move to an off-15-degree direction (e.g. ~53 deg clockwise from top)
            page.mouse.move(cx + 80, cy - 60, steps=5)
            page.mouse.up(button="left")
        assert resp_free.value.status == 200

        dom_rot_free = sym_el.evaluate("el => el.style.getPropertyValue('--symbol-rotation')")
        assert dom_rot_free.endswith("deg")
        rot_free_val = float(dom_rot_free[:-3])
        assert rot_free_val != 0

        board_after_free = _get_board_payload(client, seed)
        persisted_free = board_after_free["symbols"][0]["rotation"]
        assert persisted_free != 0
        assert persisted_free == pytest.approx(rot_free_val, abs=0.2)

        # 2. Shift-snapped rotation -> snaps to a multiple of 15 degrees
        h_box2 = rotate_handle.bounding_box()
        assert h_box2 is not None
        hx2 = h_box2["x"] + h_box2["width"] / 2
        hy2 = h_box2["y"] + h_box2["height"] / 2

        page.keyboard.down("Shift")
        try:
            with page.expect_response(
                lambda r: r.url.endswith(f"/api/symbols/{sym['id']}")
                and r.request.method == "PUT"
            ) as resp_snap:
                page.mouse.move(hx2, hy2)
                page.mouse.down(button="left")
                page.mouse.move(cx + 100, cy + 37, steps=5)
                page.mouse.up(button="left")
            assert resp_snap.value.status == 200
        finally:
            page.keyboard.up("Shift")

        board_after_snap = _get_board_payload(client, seed)
        persisted_snap = board_after_snap["symbols"][0]["rotation"]
        assert persisted_snap % 15 == 0
        assert persisted_snap != 0

        assert page_errors == []
    finally:
        page.context.close()


def test_stroke_only_hit_testing_over_underlying_card(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    card = _create_card(client, seed, title="Target Suspect", pos_x=340, pos_y=240)
    # Larger square symbol centered directly over the card with a higher z_index
    sym = _create_symbol(
        client,
        seed,
        symbol_type="square",
        color="#d9412e",
        pos_x=270,
        pos_y=170,
        width=360,
        height=280,
        z_index=50,
    )
    page, page_errors = _open_editor_page(browser, live_server, seed, wait_selector=".symbol")
    try:
        card_el = page.locator(f".card[data-id='{card['id']}']")
        sym_el = page.locator(f".symbol[data-id='{sym['id']}']")

        # 1. Click the hollow center of the symbol (which sits directly over the card)
        card_box = card_el.bounding_box()
        assert card_box is not None
        center_x = card_box["x"] + card_box["width"] / 2
        center_y = card_box["y"] + card_box["height"] / 2
        page.mouse.click(center_x, center_y)

        assert card_el.evaluate("el => el.classList.contains('selected')") is True
        assert sym_el.evaluate("el => el.classList.contains('selected')") is False

        # 2. Click directly on the symbol's stroke (top edge of the square)
        stroke_pt = _get_symbol_stroke_point(page, sym["id"], fraction=0.12)
        page.mouse.click(stroke_pt["x"], stroke_pt["y"])

        assert sym_el.evaluate("el => el.classList.contains('selected')") is True
        assert card_el.evaluate("el => el.classList.contains('selected')") is False

        assert page_errors == []
    finally:
        page.context.close()


def test_multiselect_group_drag_and_delete_key(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    card = _create_card(client, seed, title="Pinned Clue", pos_x=220, pos_y=200)
    sym = _create_symbol(
        client, seed, symbol_type="circle", color="#2e8b57", pos_x=520, pos_y=220, width=120, height=120
    )
    page, page_errors = _open_editor_page(browser, live_server, seed, wait_selector=".symbol")
    try:
        card_el = page.locator(f".card[data-id='{card['id']}']")
        sym_el = page.locator(f".symbol[data-id='{sym['id']}']")

        # 1. Select the card, then Shift+click the symbol's stroke
        card_box = card_el.bounding_box()
        assert card_box is not None
        cx = card_box["x"] + card_box["width"] / 2
        cy = card_box["y"] + card_box["height"] / 2
        page.mouse.click(cx, cy)
        assert card_el.evaluate("el => el.classList.contains('selected')") is True

        stroke_pt = _get_symbol_stroke_point(page, sym["id"], fraction=0.15)
        page.keyboard.down("Shift")
        try:
            page.mouse.click(stroke_pt["x"], stroke_pt["y"])
        finally:
            page.keyboard.up("Shift")

        assert card_el.evaluate("el => el.classList.contains('selected')") is True
        assert sym_el.evaluate("el => el.classList.contains('selected')") is True

        # 2. Drag the card -> both card and symbol move together and persist
        dx, dy = 85, 55
        with page.expect_response(
            lambda r: r.url.endswith(f"/api/boards/{seed['board_id']}/positions")
            and r.request.method == "PATCH"
        ) as resp_pos:
            page.mouse.move(cx, cy)
            page.mouse.down(button="left")
            page.mouse.move(cx + dx, cy + dy, steps=5)
            page.mouse.up(button="left")
        assert resp_pos.value.status == 200

        board_after_drag = _get_board_payload(client, seed)
        moved_card = board_after_drag["cards"][0]
        moved_sym = board_after_drag["symbols"][0]
        assert moved_card["pos_x"] == pytest.approx(card["pos_x"] + dx, abs=3)
        assert moved_card["pos_y"] == pytest.approx(card["pos_y"] + dy, abs=3)
        assert moved_sym["pos_x"] == pytest.approx(sym["pos_x"] + dx, abs=3)
        assert moved_sym["pos_y"] == pytest.approx(sym["pos_y"] + dy, abs=3)

        # 3. Press Delete -> confirm via in-app modal -> both removed from DOM and backend
        page.keyboard.press("Delete")
        page.wait_for_selector("#confirm-modal-overlay.open")
        with page.expect_response(
            lambda r: r.url.endswith(f"/api/symbols/{sym['id']}")
            and r.request.method == "DELETE"
        ) as resp_del:
            page.click("#confirm-modal-confirm-btn")
        assert resp_del.value.status == 200

        page.wait_for_function(
            "() => document.querySelectorAll('.card, .symbol').length === 0",
            timeout=3000,
        )
        board_after_del = _get_board_payload(client, seed)
        assert board_after_del["cards"] == []
        assert board_after_del["symbols"] == []

        assert page_errors == []
    finally:
        page.context.close()


def test_shared_readonly_board_renders_symbols(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    sym = _create_symbol(
        client,
        seed,
        symbol_type="magnifier",
        color="#e8b931",
        pos_x=300,
        pos_y=180,
        width=180,
        height=150,
        rotation=30,
    )
    share_res = client.post(f"/api/boards/{seed['board_id']}/share", headers=seed["headers"])
    assert share_res.status_code in (200, 201), share_res.get_json()
    share_token = share_res.get_json()["share_token"]

    page, page_errors = _open_shared_page(browser, live_server, share_token)
    try:
        sym_el = page.locator(f".symbol.symbol-readonly[data-id='{sym['id']}']")
        assert sym_el.count() == 1
        assert sym_el.get_attribute("data-symbol-type") == "magnifier"
        assert sym_el.evaluate("el => getComputedStyle(el).color") == "rgb(232, 185, 49)"
        assert sym_el.evaluate("el => el.style.width") == "180px"
        assert sym_el.evaluate("el => el.style.height") == "150px"
        assert sym_el.evaluate("el => el.style.getPropertyValue('--symbol-rotation')") == "30deg"
        assert sym_el.locator(".resize-handle").count() == 0
        assert sym_el.locator(".rotate-handle").count() == 0

        assert page_errors == []
    finally:
        page.context.close()


def test_help_modal_documents_symbols(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _create_user_and_board(client)
    page, page_errors = _open_editor_page(browser, live_server, seed)
    try:
        page.click("#help-btn")
        overlay = page.locator("#help-modal-overlay")
        assert overlay.evaluate("el => el.classList.contains('open')") is True

        body_text = page.locator("#help-modal-body").text_content() or ""
        assert "Symbols" in body_text
        assert "15°" in body_text

        assert page_errors == []
    finally:
        page.context.close()
