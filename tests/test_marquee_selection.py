"""Playwright E2E tests for mouse-drag area (marquee) selection on the corkboard."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright
from werkzeug.serving import make_server

from app import app
from detectiveboard.config import AUTH_COOKIE_NAME
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _seed_marquee_board(
    client: Any,
    username: str = "detective_marquee",
    *,
    with_far_card: bool = False,
    with_rotated_symbol: bool = False,
) -> dict[str, Any]:
    reg_res = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert reg_res.status_code == 201, reg_res.get_json()
    token = extract_auth_cookie(reg_res)
    headers = auth_cookie_header(token)

    board_res = client.post(
        "/api/boards",
        json={"name": "Marquee Case"},
        headers=headers,
    )
    assert board_res.status_code == 201, board_res.get_json()
    board_id = board_res.get_json()["id"]

    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Card One",
            "description": "Primary suspect",
            "pos_x": "160",
            "pos_y": "160",
        },
        headers=headers,
    ).get_json()

    c2 = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Card Two",
            "description": "Secondary clue",
            "pos_x": "460",
            "pos_y": "160",
        },
        headers=headers,
    ).get_json()

    n1 = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Important sticky note", "pos_x": "160", "pos_y": "400"},
        headers=headers,
    ).get_json()

    sym1 = client.post(
        f"/api/boards/{board_id}/symbols",
        json={
            "symbol_type": "circle",
            "color": "#d9412e",
            "pos_x": "480",
            "pos_y": "400",
            "width": 120,
            "height": 120,
            "rotation": 0,
        },
        headers=headers,
    ).get_json()

    far_card = None
    if with_far_card:
        far_card = client.post(
            f"/api/boards/{board_id}/cards",
            data={
                "title": "Far Offscreen Card",
                "description": "Requires auto-pan to reach",
                "pos_x": "1850",
                "pos_y": "240",
            },
            headers=headers,
        ).get_json()

    rot_sym = None
    if with_rotated_symbol:
        rot_sym = client.post(
            f"/api/boards/{board_id}/symbols",
            json={
                "symbol_type": "arrow",
                "color": "#2e8b57",
                "pos_x": "780",
                "pos_y": "260",
                "width": 260,
                "height": 44,
                "rotation": 45,
            },
            headers=headers,
        ).get_json()

    share_res = client.post(f"/api/boards/{board_id}/share", headers=headers)
    assert share_res.status_code in (200, 201), share_res.get_json()
    share_token = share_res.get_json()["share_token"]

    return {
        "token": token,
        "headers": headers,
        "board_id": board_id,
        "share_token": share_token,
        "c1": c1,
        "c2": c2,
        "n1": n1,
        "sym1": sym1,
        "far_card": far_card,
        "rot_sym": rot_sym,
    }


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


def _open_editor(browser: Browser, base_url: str, seed: dict[str, Any]) -> Page:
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
    page.wait_for_selector(".symbol")
    return page


def _world_to_screen(page: Page, wx: float, wy: float) -> tuple[float, float]:
    pt = page.evaluate(
        """async ({ wx, wy }) => {
            const { viewport } = await import('/static/js/viewport.js');
            const rect = document.getElementById('board').getBoundingClientRect();
            return {
                x: rect.left + viewport.panX + wx * viewport.zoom,
                y: rect.top + viewport.panY + wy * viewport.zoom,
            };
        }""",
        {"wx": wx, "wy": wy},
    )
    return float(pt["x"]), float(pt["y"])


def _selected_ids(page: Page) -> dict[str, list[int]]:
    return page.evaluate(
        """async () => {
            const { state } = await import('/static/js/board/state.js');
            return {
                cards: [...state.selectedCardIds].sort((a, b) => a - b),
                notes: [...state.selectedNoteIds].sort((a, b) => a - b),
                symbols: [...state.selectedSymbolIds].sort((a, b) => a - b),
            };
        }"""
    )


def _get_item_pos(page: Page, selector: str) -> tuple[float, float]:
    pos = page.evaluate(
        """(sel) => {
            const el = document.querySelector(sel);
            return { x: parseFloat(el.style.left), y: parseFloat(el.style.top) };
        }""",
        selector,
    )
    return float(pos["x"]), float(pos["y"])


def test_marquee_selects_mixed_items_live_forward_and_reverse_and_multidrags(
    client: Any, live_server: str, browser: Browser
) -> None:
    seed = _seed_marquee_board(client, "marquee_mixed")
    page = _open_editor(browser, live_server, seed)
    try:
        # Forward drag (top-left -> bottom-right) partially overlapping c1, n1, and sym1 (not c2).
        # c1: (160,160)..(370, ~250); n1: (160,400)..(320,530); sym1: (480,400)..(600,520)
        # Wait: keep maxY below c2 bottom (~250) on right? Actually c2 is at (460,160).
        # Drag from (120, 300) to (520, 440) -> intersects n1 and sym1, misses c1 and c2!
        sx, sy = _world_to_screen(page, 120, 320)
        ex, ey = _world_to_screen(page, 520, 440)

        page.mouse.move(sx, sy)
        page.mouse.down()
        page.mouse.move(ex, ey, steps=10)

        # While still dragging: marquee visible, live selection active, selection-bar hidden.
        assert page.locator("#selection-marquee.active").is_visible()
        assert "visible" not in (page.locator("#selection-bar").get_attribute("class") or "").split()
        live_sel = _selected_ids(page)
        assert live_sel == {"cards": [], "notes": [seed["n1"]["id"]], "symbols": [seed["sym1"]["id"]]}

        page.mouse.up()

        # After release: marquee hidden, selection bar visible with count, selection persisted.
        assert not page.locator("#selection-marquee").evaluate("el => el.classList.contains('active')")
        expect(page.locator("#selection-bar.visible")).to_be_visible()
        assert page.locator("#selection-count").text_content() == "2 selected"
        assert _selected_ids(page) == {"cards": [], "notes": [seed["n1"]["id"]], "symbols": [seed["sym1"]["id"]]}

        # Reverse drag (bottom-right -> top-left) starting on empty space outside sym1
        # and partially intersecting c1, c2, n1, and sym1.
        rsx, rsy = _world_to_screen(page, 640, 560)
        rex, rey = _world_to_screen(page, 300, 210)
        page.mouse.move(rsx, rsy)
        page.mouse.down()
        page.mouse.move(rex, rey, steps=10)
        assert page.locator("#selection-marquee.active").is_visible()
        page.mouse.up()

        expected_all = {
            "cards": sorted([seed["c1"]["id"], seed["c2"]["id"]]),
            "notes": [seed["n1"]["id"]],
            "symbols": [seed["sym1"]["id"]],
        }
        assert _selected_ids(page) == expected_all
        assert page.locator("#selection-count").text_content() == "4 selected"

        # Multi-drag all selected items by dragging c1.
        c1_before = _get_item_pos(page, f'.card[data-id="{seed["c1"]["id"]}"]')
        n1_before = _get_item_pos(page, f'.note[data-id="{seed["n1"]["id"]}"]')
        c1_box = page.locator(f'.card[data-id="{seed["c1"]["id"]}"]').bounding_box()
        assert c1_box is not None
        page.mouse.move(c1_box["x"] + 60, c1_box["y"] + 40)
        page.mouse.down()
        page.mouse.move(c1_box["x"] + 120, c1_box["y"] + 80, steps=6)
        page.mouse.up()
        page.wait_for_timeout(120)

        c1_after = _get_item_pos(page, f'.card[data-id="{seed["c1"]["id"]}"]')
        n1_after = _get_item_pos(page, f'.note[data-id="{seed["n1"]["id"]}"]')
        assert c1_after[0] - c1_before[0] > 30
        assert n1_after[0] - n1_before[0] > 30
    finally:
        page.context.close()


def test_marquee_rotated_symbol_obb_hit_testing(
    client: Any, live_server: str, browser: Browser
) -> None:
    seed = _seed_marquee_board(client, "marquee_obb", with_rotated_symbol=True)
    page = _open_editor(browser, live_server, seed)
    try:
        sym = seed["rot_sym"]
        assert sym is not None
        # Center = (780 + 130, 260 + 22) = (910, 282), width=260, height=44, rotation=45 deg.
        # Top-right AABB corner (~975..1020, 175..215) is inside the AABB
        # but well outside the 45-deg rotated bar running top-left to bottom-right.
        sx1, sy1 = _world_to_screen(page, 975, 175)
        ex1, ey1 = _world_to_screen(page, 1020, 215)
        page.mouse.move(sx1, sy1)
        page.mouse.down()
        page.mouse.move(ex1, ey1, steps=6)
        assert page.locator("#selection-marquee.active").is_visible()
        page.mouse.up()
        assert _selected_ids(page)["symbols"] == []

        # Start on empty board space (860, 315) and drag across the rotated bar center (910, 282).
        sx2, sy2 = _world_to_screen(page, 860, 315)
        ex2, ey2 = _world_to_screen(page, 920, 265)
        page.mouse.move(sx2, sy2)
        page.mouse.down()
        page.mouse.move(ex2, ey2, steps=6)
        assert page.locator("#selection-marquee.active").is_visible()
        page.mouse.up()
        assert _selected_ids(page)["symbols"] == [sym["id"]]
    finally:
        page.context.close()


def test_marquee_works_when_zoomed_and_panned(
    client: Any, live_server: str, browser: Browser
) -> None:
    seed = _seed_marquee_board(client, "marquee_zoom_pan")
    page = _open_editor(browser, live_server, seed)
    try:
        page.evaluate(
            """async () => {
                const { viewport, updateTransform } = await import('/static/js/viewport.js');
                viewport.zoom = 0.65;
                viewport.panX = 210;
                viewport.panY = 95;
                updateTransform();
            }"""
        )

        # Select only c2 (460, 160) with a tight box around its upper-right area.
        sx, sy = _world_to_screen(page, 445, 145)
        ex, ey = _world_to_screen(page, 680, 250)
        page.mouse.move(sx, sy)
        page.mouse.down()
        page.mouse.move(ex, ey, steps=8)
        page.mouse.up()

        assert _selected_ids(page) == {
            "cards": [seed["c2"]["id"]],
            "notes": [],
            "symbols": [],
        }
    finally:
        page.context.close()


def test_marquee_shift_drag_is_additive(
    client: Any, live_server: str, browser: Browser
) -> None:
    seed = _seed_marquee_board(client, "marquee_shift")
    page = _open_editor(browser, live_server, seed)
    try:
        # First select c1 via click.
        page.locator(f'.card[data-id="{seed["c1"]["id"]}"]').click()
        assert _selected_ids(page)["cards"] == [seed["c1"]["id"]]

        # Shift + drag over n1 only.
        sx, sy = _world_to_screen(page, 130, 380)
        ex, ey = _world_to_screen(page, 340, 550)
        page.keyboard.down("Shift")
        page.mouse.move(sx, sy)
        page.mouse.down()
        page.mouse.move(ex, ey, steps=8)
        page.mouse.up()
        page.keyboard.up("Shift")

        assert _selected_ids(page) == {
            "cards": [seed["c1"]["id"]],
            "notes": [seed["n1"]["id"]],
            "symbols": [],
        }
        assert page.locator("#selection-count").text_content() == "2 selected"
    finally:
        page.context.close()


def test_marquee_escape_cancels_and_restores_previous_selection(
    client: Any, live_server: str, browser: Browser
) -> None:
    seed = _seed_marquee_board(client, "marquee_escape")
    page = _open_editor(browser, live_server, seed)
    try:
        # Select c1 first.
        page.locator(f'.card[data-id="{seed["c1"]["id"]}"]').click()
        assert _selected_ids(page) == {"cards": [seed["c1"]["id"]], "notes": [], "symbols": []}

        # Start marquee drag over c2 and sym1 (not c1).
        sx, sy = _world_to_screen(page, 440, 140)
        ex, ey = _world_to_screen(page, 640, 540)
        page.mouse.move(sx, sy)
        page.mouse.down()
        page.mouse.move(ex, ey, steps=8)

        assert page.locator("#selection-marquee.active").is_visible()
        assert seed["c2"]["id"] in _selected_ids(page)["cards"]

        # Cancel with Escape before releasing mouse.
        page.keyboard.press("Escape")
        page.mouse.up()

        assert not page.locator("#selection-marquee").evaluate("el => el.classList.contains('active')")
        assert _selected_ids(page) == {"cards": [seed["c1"]["id"]], "notes": [], "symbols": []}
        expect(page.locator("#selection-bar.visible")).to_be_visible()
    finally:
        page.context.close()


def test_marquee_auto_pans_near_right_edge_to_capture_offscreen_card(
    client: Any, live_server: str, browser: Browser
) -> None:
    seed = _seed_marquee_board(client, "marquee_autopan", with_far_card=True)
    far_card = seed["far_card"]
    assert far_card is not None
    page = _open_editor(browser, live_server, seed)
    try:
        # Set zoom = 1, panX = 0, panY = 0 so far_card at x=1850 is off-screen right (viewport 1280px).
        initial_pan = page.evaluate(
            """async () => {
                const { viewport, updateTransform } = await import('/static/js/viewport.js');
                viewport.zoom = 1;
                viewport.panX = 0;
                viewport.panY = 0;
                updateTransform();
                return viewport.panX;
            }"""
        )

        # Start drag inside viewport on empty space (y=280 aligns with far_card), move to right edge margin.
        page.mouse.move(900, 280)
        page.mouse.down()
        page.mouse.move(1272, 280, steps=8)

        deadline = time.time() + 4.0
        captured = False
        while time.time() < deadline:
            sel = _selected_ids(page)
            if far_card["id"] in sel["cards"]:
                captured = True
                break
            page.wait_for_timeout(60)

        page.mouse.up()

        final_pan = page.evaluate(
            """async () => {
                const { viewport } = await import('/static/js/viewport.js');
                return viewport.panX;
            }"""
        )
        assert final_pan < initial_pan - 400
        assert captured is True
        assert far_card["id"] in _selected_ids(page)["cards"]
    finally:
        page.context.close()


def test_marquee_non_regression_click_dblclick_textarea_and_shared_board(
    client: Any, live_server: str, browser: Browser
) -> None:
    seed = _seed_marquee_board(client, "marquee_nonreg")
    page = _open_editor(browser, live_server, seed)
    try:
        # 1. Single click on empty board still deselects.
        page.locator(f'.card[data-id="{seed["c1"]["id"]}"]').click()
        assert _selected_ids(page)["cards"] == [seed["c1"]["id"]]
        empty_x, empty_y = _world_to_screen(page, 900, 120)
        page.mouse.click(empty_x, empty_y)
        assert _selected_ids(page) == {"cards": [], "notes": [], "symbols": []}

        # 2. Double click on empty board still opens the create-card modal.
        page.mouse.dblclick(empty_x, empty_y)
        assert page.locator("#modal-overlay.open").is_visible()
        page.keyboard.press("Escape")
        assert not page.locator("#modal-overlay").evaluate("el => el.classList.contains('open')")

        # 3. Dragging inside an editing note textarea does NOT activate marquee.
        note_loc = page.locator(f'.note[data-id="{seed["n1"]["id"]}"]')
        note_loc.dblclick()
        ta = note_loc.locator("textarea.note-edit-area")
        ta.wait_for(state="visible")
        ta_box = ta.bounding_box()
        assert ta_box is not None
        page.mouse.move(ta_box["x"] + 12, ta_box["y"] + 12)
        page.mouse.down()
        page.mouse.move(ta_box["x"] + 90, ta_box["y"] + 30, steps=6)
        assert not page.locator("#selection-marquee").evaluate("el => el.classList.contains('active')")
        page.mouse.up()
        page.keyboard.press("Escape")

        # 4. Shared read-only board does NOT activate marquee.
        shared_ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        shared_page = shared_ctx.new_page()
        try:
            shared_page.goto(f"{live_server}/share/{seed['share_token']}", wait_until="networkidle")
            shared_page.wait_for_selector(".card")
            assert shared_page.locator("#selection-marquee").count() == 0
            shared_page.mouse.move(100, 120)
            shared_page.mouse.down()
            shared_page.mouse.move(600, 500, steps=8)
            assert shared_page.locator(".card.selected").count() == 0
            shared_page.mouse.up()
        finally:
            shared_ctx.close()
    finally:
        page.context.close()
