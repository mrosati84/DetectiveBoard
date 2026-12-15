"""Automated headless Chromium UI verification for yarn spotlight & drag lift/tilt."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, sync_playwright
from werkzeug.serving import make_server

from app import app
from detectiveboard.config import AUTH_COOKIE_NAME
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _seed_board_data(client: Any) -> dict[str, Any]:
    """Create a user, board, 3 cards (one inactive), 1 note, 2 yarns, and a share token."""
    reg_res = client.post(
        "/api/auth/register",
        json={"username": "detective_ui", "password": "password123"},
    )
    assert reg_res.status_code == 201, reg_res.get_json()
    token = extract_auth_cookie(reg_res)
    headers = auth_cookie_header(token)

    board_res = client.post(
        "/api/boards",
        json={"name": "UI Interaction Case"},
        headers=headers,
    )
    assert board_res.status_code == 201
    board_id = board_res.get_json()["id"]

    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Suspect Alpha",
            "description": "Connected primary",
            "pos_x": "100",
            "pos_y": "120",
        },
        headers=headers,
    ).get_json()

    c2 = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Suspect Beta",
            "description": "Connected inactive",
            "pos_x": "440",
            "pos_y": "140",
            "inactive": "true",
        },
        headers=headers,
    ).get_json()

    c3 = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Unrelated Lead",
            "description": "Not connected to yarn 1",
            "pos_x": "760",
            "pos_y": "140",
        },
        headers=headers,
    ).get_json()

    c4 = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Secondary Lead",
            "description": "Connected to yarn 2",
            "pos_x": "760",
            "pos_y": "360",
        },
        headers=headers,
    ).get_json()

    note = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Check alibi at midnight", "pos_x": "140", "pos_y": "380"},
        headers=headers,
    ).get_json()

    conn1 = client.post(
        "/api/connections",
        json={"card_id_1": c1["id"], "card_id_2": c2["id"]},
        headers=headers,
    ).get_json()

    conn2 = client.post(
        "/api/connections",
        json={"card_id_1": c3["id"], "card_id_2": c4["id"]},
        headers=headers,
    ).get_json()

    share_res = client.post(f"/api/boards/{board_id}/share", headers=headers)
    assert share_res.status_code in (200, 201)
    share_token = share_res.get_json()["share_token"]

    return {
        "token": token,
        "board_id": board_id,
        "share_token": share_token,
        "cards": [c1, c2, c3, c4],
        "note": note,
        "connections": [conn1, conn2],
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


def _open_editor_page(
    browser: Browser,
    base_url: str,
    seed: dict[str, Any],
    *,
    reduced_motion: str = "no-preference",
) -> Page:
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
    if reduced_motion == "reduce":
        page.emulate_media(reduced_motion="reduce")
    page.goto(f"{base_url}/board", wait_until="networkidle")
    page.click("#menu-toggle")
    page.wait_for_selector(".board-item-name")
    page.click(".board-item-name")
    page.wait_for_selector("#connections-svg .yarn-group")
    page.wait_for_selector(".card")
    page.wait_for_selector(".note")
    return page


def _open_shared_page(
    browser: Browser,
    base_url: str,
    seed: dict[str, Any],
    *,
    reduced_motion: str = "no-preference",
) -> Page:
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    if reduced_motion == "reduce":
        page.emulate_media(reduced_motion="reduce")
    page.goto(f"{base_url}/share/{seed['share_token']}", wait_until="networkidle")
    page.wait_for_selector("#connections-svg .yarn-group")
    page.wait_for_selector(".card")
    page.wait_for_selector(".note")
    return page


def _get_yarn_probe_point(page: Page, index: int = 0, perp_offset: float = 0.0) -> dict[str, float]:
    """Return viewport (x, y) at midpoint of yarn `index`, offset perpendicularly by `perp_offset` px."""
    return page.evaluate(
        """({ index, perpOffset }) => {
            const hit = document.querySelectorAll('#connections-svg .yarn-hit')[index];
            const len = hit.getTotalLength();
            const pt = hit.getPointAtLength(len / 2);
            const ptNext = hit.getPointAtLength(Math.min(len, len / 2 + 1));
            const tx = ptNext.x - pt.x;
            const ty = ptNext.y - pt.y;
            const norm = Math.hypot(tx, ty) || 1;
            const nx = -ty / norm;
            const ny = tx / norm;
            const svgRect = document.getElementById('connections-svg').getBoundingClientRect();
            const scale = svgRect.width / 10000;
            return {
                x: svgRect.left + (pt.x + nx * perpOffset) * scale,
                y: svgRect.top + (pt.y + ny * perpOffset) * scale,
            };
        }""",
        {"index": index, "perpOffset": perp_offset},
    )


def _decompose_transform(matrix_str: str) -> tuple[float, float]:
    """Return (angle_deg, scale) from CSS `matrix(a, b, c, d, tx, ty)`."""
    assert matrix_str.startswith("matrix("), f"Expected matrix(...), got {matrix_str!r}"
    parts = [float(x.strip()) for x in matrix_str[7:-1].split(",")]
    a, b = parts[0], parts[1]
    angle_deg = math.degrees(math.atan2(b, a))
    scale = math.hypot(a, b)
    return angle_deg, scale


@pytest.mark.parametrize("view_mode", ["editor", "shared"])
def test_yarn_hit_area_and_hover_intent_delay(
    browser: Browser, live_server: str, client: Any, view_mode: str
) -> None:
    seed = _seed_board_data(client)
    page = (
        _open_editor_page(browser, live_server, seed)
        if view_mode == "editor"
        else _open_shared_page(browser, live_server, seed)
    )
    try:
        # 1. Verify SVG yarn structure and ~10-12px transparent hit-area
        hit_info = page.evaluate(
            """() => {
                const groups = [...document.querySelectorAll('#connections-svg .yarn-group')];
                return groups.map(g => {
                    const hit = g.querySelector('.yarn-hit');
                    const line = g.querySelector('.yarn-line');
                    const shadow = g.querySelector('.yarn-shadow');
                    return {
                        hasAll: Boolean(hit && line && shadow),
                        stroke: hit.getAttribute('stroke'),
                        strokeWidth: parseFloat(hit.getAttribute('stroke-width')),
                        pointerEvents: getComputedStyle(hit).pointerEvents,
                        lineWidth: parseFloat(line.getAttribute('stroke-width')),
                    };
                });
            }"""
        )
        assert len(hit_info) == 2
        for info in hit_info:
            assert info["hasAll"] is True
            assert info["stroke"] == "transparent"
            assert 10.0 <= info["strokeWidth"] <= 12.0
            assert info["pointerEvents"] == "stroke"
            assert info["lineWidth"] == pytest.approx(2.5)

        # 2. Fast sweep (<60ms) across yarn must NOT trigger spotlight
        pt = _get_yarn_probe_point(page, index=0, perp_offset=4.0)
        page.mouse.move(pt["x"], pt["y"])
        # Immediately check (<60ms): spotlight must not be active yet
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
        time.sleep(0.035)
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
        # Leave before hover-intent delay completes and wait >120ms to ensure no delayed flash
        page.mouse.move(10, 10)
        time.sleep(0.14)
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False

        # 3. Hovering off-center inside 11px hit-area (4px perpendicular, outside 2.5px visible stroke)
        #    does not activate <60ms, and activates after ~100ms
        page.mouse.move(pt["x"], pt["y"])
        time.sleep(0.04)
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
        page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )

        # Verify hovered yarn + both connected cards are marked
        state = page.evaluate(
            """() => ({
                hoveredCount: document.querySelectorAll('#connections-svg .yarn-group.yarn-hovered').length,
                connectedCount: document.querySelectorAll('.card.spotlight-connected').length,
            })"""
        )
        assert state["hoveredCount"] == 1
        assert state["connectedCount"] == 2
    finally:
        page.context.close()


@pytest.mark.parametrize("view_mode", ["editor", "shared"])
def test_yarn_spotlight_dimming_elevation_and_chrome(
    browser: Browser, live_server: str, client: Any, view_mode: str
) -> None:
    seed = _seed_board_data(client)
    page = (
        _open_editor_page(browser, live_server, seed)
        if view_mode == "editor"
        else _open_shared_page(browser, live_server, seed)
    )
    try:
        # Pan/zoom the board via wheel so #canvas has an active CSS transform stacking context
        page.mouse.move(640, 400)
        page.mouse.wheel(40, 30)
        assert page.evaluate("document.getElementById('canvas').style.transform") != ""

        if view_mode == "editor":
            # Keep menu closed then check #auth-header, #toolbar, #menu,
            # and also test an open modal separately.
            pass

        pt = _get_yarn_probe_point(page, index=0, perp_offset=0.0)
        page.mouse.move(pt["x"], pt["y"])
        page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        # Allow the ~160ms dimming CSS transitions to complete before reading final computed styles
        time.sleep(0.24)

        styles = page.evaluate(
            """() => {
                const board = document.getElementById('board');
                const canvas = document.getElementById('canvas');
                const before = getComputedStyle(board, '::before');
                const allCards = [...document.querySelectorAll('.card')];
                const connCards = allCards.filter(c => c.classList.contains('spotlight-connected'));
                const nonConnCards = allCards.filter(c => !c.classList.contains('spotlight-connected'));
                const inactiveConn = connCards.find(c => c.classList.contains('card-inactive'));
                const activeConn = connCards.find(c => !c.classList.contains('card-inactive'));
                const note = document.querySelector('.note');
                const hoveredGroup = document.querySelector('#connections-svg .yarn-group.yarn-hovered');
                const hoveredLine = hoveredGroup.querySelector('.yarn-line');
                const otherGroup = document.querySelector('#connections-svg .yarn-group:not(.yarn-hovered)');
                const svg = document.getElementById('connections-svg');
                const authHeader = document.getElementById('auth-header');
                const toolbar = document.getElementById('toolbar');
                const menu = document.getElementById('menu');

                const readChrome = (el) => el ? {
                    filter: getComputedStyle(el).filter,
                    opacity: parseFloat(getComputedStyle(el).opacity),
                    zIndex: parseInt(getComputedStyle(el).zIndex, 10),
                } : null;

                return {
                    boardZ: getComputedStyle(board).zIndex,
                    canvasZ: parseInt(getComputedStyle(canvas).zIndex, 10),
                    beforeZ: parseInt(before.zIndex, 10),
                    beforeOpacity: parseFloat(before.opacity),
                    beforeBg: before.backgroundColor,
                    beforeTransitionDuration: before.transitionDuration,
                    activeConnZ: parseInt(getComputedStyle(activeConn).zIndex, 10),
                    activeConnFilter: getComputedStyle(activeConn).filter,
                    activeConnOpacity: parseFloat(getComputedStyle(activeConn).opacity),
                    inactiveConnZ: parseInt(getComputedStyle(inactiveConn).zIndex, 10),
                    inactiveConnFilter: getComputedStyle(inactiveConn).filter,
                    inactiveConnOpacity: parseFloat(getComputedStyle(inactiveConn).opacity),
                    nonConnFilter: getComputedStyle(nonConnCards[0]).filter,
                    nonConnZ: parseInt(getComputedStyle(nonConnCards[0]).zIndex, 10),
                    nonConnTransition: getComputedStyle(nonConnCards[0]).transition,
                    noteFilter: getComputedStyle(note).filter,
                    noteZ: parseInt(getComputedStyle(note).zIndex, 10),
                    svgZ: parseInt(getComputedStyle(svg).zIndex, 10),
                    hoveredGroupOpacity: parseFloat(getComputedStyle(hoveredGroup).opacity),
                    hoveredLineStroke: getComputedStyle(hoveredLine).stroke,
                    hoveredLineWidth: parseFloat(getComputedStyle(hoveredLine).strokeWidth),
                    hoveredLineFilter: getComputedStyle(hoveredLine).filter,
                    otherGroupOpacity: parseFloat(getComputedStyle(otherGroup).opacity),
                    otherGroupTransitionDuration: getComputedStyle(otherGroup).transitionDuration,
                    authHeader: readChrome(authHeader),
                    toolbar: readChrome(toolbar),
                    menu: readChrome(menu),
                };
            }"""
        )

        # Cork dimming overlay sits behind #canvas so transformed #canvas does not trap connected cards
        assert styles["boardZ"] == "auto"
        assert styles["beforeZ"] == 0
        assert styles["canvasZ"] == 1
        assert styles["beforeOpacity"] == pytest.approx(1.0)
        assert "0, 0, 0, 0.5" in styles["beforeBg"]
        assert styles["beforeTransitionDuration"] == "0.16s"

        # Connected cards elevated above resting cards/notes and below #connections-svg
        assert 10 < styles["activeConnZ"] < styles["svgZ"]
        assert styles["activeConnZ"] == 30
        assert styles["activeConnFilter"] == "brightness(1)"
        assert styles["activeConnOpacity"] == pytest.approx(1.0)

        # Inactive connected card preserves opacity 0.4 and saturate(0.3) while elevated
        assert styles["inactiveConnZ"] == 30
        assert styles["inactiveConnOpacity"] == pytest.approx(0.4)
        assert "saturate(0.3)" in styles["inactiveConnFilter"]
        assert "brightness(0.48)" not in styles["inactiveConnFilter"]

        # Non-connected cards and sticky notes dim (~45-55% darkening) with ~150-180ms transition
        assert "brightness(0.48)" in styles["nonConnFilter"]
        assert styles["nonConnZ"] == 10
        assert "filter 0.16s" in styles["nonConnTransition"]
        assert "brightness(0.48)" in styles["noteFilter"]
        assert styles["noteZ"] == 10

        # Hovered yarn stays crisp & highlighted; other yarns dim
        assert styles["hoveredGroupOpacity"] == pytest.approx(1.0)
        assert styles["hoveredLineStroke"] == "rgb(232, 34, 0)"
        assert styles["hoveredLineWidth"] == pytest.approx(3.2)
        assert "drop-shadow" in styles["hoveredLineFilter"]
        assert styles["otherGroupOpacity"] == pytest.approx(0.25)
        assert styles["otherGroupTransitionDuration"] == "0.16s"

        # UI chrome stays completely unaffected above #board
        assert styles["authHeader"]["filter"] == "none"
        assert styles["authHeader"]["opacity"] == pytest.approx(1.0)
        assert styles["authHeader"]["zIndex"] >= 400
        if view_mode == "editor":
            assert styles["toolbar"]["filter"] == "none"
            assert styles["toolbar"]["opacity"] == pytest.approx(1.0)
            assert styles["toolbar"]["zIndex"] >= 200
            assert styles["menu"]["filter"] == "none"
            assert styles["menu"]["opacity"] == pytest.approx(1.0)
            assert styles["menu"]["zIndex"] >= 190

            # Verify open modal also stays undimmed above #board
            page.evaluate("async () => (await import('/static/js/board/modals.js')).openHelpModal()")
            modal_style = page.evaluate(
                """() => {
                    const m = document.getElementById('help-modal-overlay');
                    const s = getComputedStyle(m);
                    return { filter: s.filter, opacity: parseFloat(s.opacity), zIndex: parseInt(s.zIndex, 10) };
                }"""
            )
            assert modal_style["filter"] == "none"
            assert modal_style["opacity"] == pytest.approx(1.0)
            assert modal_style["zIndex"] >= 300
    finally:
        page.context.close()


@pytest.mark.parametrize("view_mode", ["editor", "shared"])
def test_yarn_spotlight_cleanup_suppression_and_reduced_motion(
    browser: Browser, live_server: str, client: Any, view_mode: str
) -> None:
    seed = _seed_board_data(client)
    page = (
        _open_editor_page(browser, live_server, seed)
        if view_mode == "editor"
        else _open_shared_page(browser, live_server, seed)
    )
    try:
        pt = _get_yarn_probe_point(page, index=0, perp_offset=0.0)

        # 1. Mouseleave clears spotlight
        page.mouse.move(pt["x"], pt["y"])
        page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        page.mouse.move(10, 10)
        page.wait_for_function(
            "() => !document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        assert page.evaluate("document.querySelectorAll('.spotlight-connected, .yarn-hovered').length") == 0

        # 2. Board re-render clears spotlight
        page.mouse.move(pt["x"], pt["y"])
        page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        if view_mode == "editor":
            page.evaluate("async () => (await import('/static/js/board/yarn.js')).renderConnections()")
        else:
            page.evaluate(
                "async () => { const m = await import('/static/js/shared.js'); m.renderConnections([], m.getCards()); }"
            )
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
        assert page.evaluate("document.querySelectorAll('.spotlight-connected, .yarn-hovered').length") == 0

        if view_mode == "shared":
            # Restore connections for pan test
            page.goto(f"{live_server}/share/{seed['share_token']}", wait_until="networkidle")
            page.wait_for_selector("#connections-svg .yarn-group")

        # 2.5 Wheel clears active spotlight
        page.mouse.move(pt["x"], pt["y"])
        page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        page.mouse.wheel(0, 20)
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
        page.evaluate("async () => (await import('/static/js/viewport.js')).resetPan()")

        # 3. Middle-mouse pan clears active spotlight & suppresses spotlight while panning
        pt = _get_yarn_probe_point(page, index=0, perp_offset=0.0)
        page.mouse.move(pt["x"], pt["y"])
        page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        page.mouse.move(640, 400)
        page.mouse.down(button="middle")
        assert page.evaluate("document.getElementById('board').classList.contains('panning')") is True
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
        pt2 = _get_yarn_probe_point(page, index=0, perp_offset=0.0)
        page.mouse.move(pt2["x"], pt2["y"])
        time.sleep(0.15)
        assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
        page.mouse.up(button="middle")
        page.evaluate("async () => (await import('/static/js/viewport.js')).resetPan()")

        if view_mode == "editor":
            # 4. Card drag suppresses spotlight
            dragged_card_id = page.locator(".card").first.get_attribute("data-id")
            assert dragged_card_id is not None
            dragged_card = page.locator(f".card[data-id='{dragged_card_id}']")
            card_box = dragged_card.bounding_box()
            assert card_box is not None
            cx = card_box["x"] + card_box["width"] / 2
            cy = card_box["y"] + card_box["height"] / 2
            page.mouse.move(cx, cy)
            page.mouse.down(button="left")
            page.mouse.move(cx + 12, cy + 12)
            assert dragged_card.evaluate("el => el.classList.contains('dragging')") is True
            # Move cursor onto second yarn while dragging card
            yarn2_pt = _get_yarn_probe_point(page, index=1, perp_offset=0.0)
            page.mouse.move(yarn2_pt["x"], yarn2_pt["y"])
            time.sleep(0.15)
            assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
            page.mouse.up(button="left")

            # 5. Note drag suppresses spotlight
            note_box = page.locator(".note").first.bounding_box()
            assert note_box is not None
            nx = note_box["x"] + note_box["width"] / 2
            ny = note_box["y"] + note_box["height"] / 2
            page.mouse.move(nx, ny)
            page.mouse.down(button="left")
            page.mouse.move(nx + 12, ny + 12)
            assert page.locator(".note").first.evaluate("el => el.classList.contains('dragging')") is True
            page.mouse.move(yarn2_pt["x"], yarn2_pt["y"])
            time.sleep(0.15)
            assert page.evaluate("document.getElementById('board').classList.contains('yarn-spotlight')") is False
            page.mouse.up(button="left")

            # 6. Click & dblclick passthrough on .yarn-hit
            # Select an untouched card (card 2), then click .yarn-hit to deselect it
            target_card = page.locator(f".card[data-id='{seed['cards'][1]['id']}']")
            target_card.click()
            assert target_card.evaluate("el => el.classList.contains('selected')") is True
            yarn2_pt = _get_yarn_probe_point(page, index=1, perp_offset=0.0)
            page.mouse.click(yarn2_pt["x"], yarn2_pt["y"])
            assert target_card.evaluate("el => el.classList.contains('selected')") is False

            # Double-click .yarn-hit opens create card modal
            page.mouse.dblclick(yarn2_pt["x"], yarn2_pt["y"])
            assert page.evaluate("document.getElementById('modal-overlay').classList.contains('open')") is True
            page.evaluate("async () => (await import('/static/js/board/cards.js')).closeModal()")
    finally:
        page.context.close()

    # 7. prefers-reduced-motion: reduce disables spotlight transitions
    rm_page = (
        _open_editor_page(browser, live_server, seed, reduced_motion="reduce")
        if view_mode == "editor"
        else _open_shared_page(browser, live_server, seed, reduced_motion="reduce")
    )
    try:
        rm_pt = _get_yarn_probe_point(rm_page, index=0, perp_offset=0.0)
        rm_page.mouse.move(rm_pt["x"], rm_pt["y"])
        rm_page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        durations = rm_page.evaluate(
            """() => ({
                before: getComputedStyle(document.getElementById('board'), '::before').transitionDuration,
                card: getComputedStyle(document.querySelector('.card')).transitionDuration,
                note: getComputedStyle(document.querySelector('.note')).transitionDuration,
                yarnGroup: getComputedStyle(document.querySelector('#connections-svg .yarn-group')).transitionDuration,
                yarnLine: getComputedStyle(document.querySelector('#connections-svg .yarn-line')).transitionDuration,
            })"""
        )
        assert durations == {
            "before": "0s",
            "card": "0s",
            "note": "0s",
            "yarnGroup": "0s",
            "yarnLine": "0s",
        }
    finally:
        rm_page.context.close()


@pytest.mark.parametrize("item_selector,expected_base_z", [(".card", 10), (".note", 10)])
def test_drag_lift_and_tilt_mouse_and_touch(
    browser: Browser,
    live_server: str,
    client: Any,
    item_selector: str,
    expected_base_z: int,
) -> None:
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        item_id = page.locator(item_selector).first.get_attribute("data-id")
        assert item_id is not None
        item = page.locator(f"{item_selector}[data-id='{item_id}']")
        resting = item.evaluate(
            """el => {
                const s = getComputedStyle(el);
                return {
                    zIndex: parseInt(s.zIndex, 10),
                    boxShadow: s.boxShadow,
                    transition: s.transition,
                };
            }"""
        )
        assert resting["zIndex"] == expected_base_z
        assert "0.13s ease-out" in resting["transition"] or "130ms ease-out" in resting["transition"]

        box = item.bounding_box()
        assert box is not None
        cx = box["x"] + box["width"] / 2
        cy = box["y"] + box["height"] / 2

        # 1. Mouse movement <= 3px does NOT apply .dragging (click selects without twitching)
        page.mouse.move(cx, cy)
        page.mouse.down(button="left")
        page.mouse.move(cx + 3, cy)
        assert item.evaluate("el => el.classList.contains('dragging')") is False

        # 2. Mouse movement > 3px applies .dragging with ~1.5deg tilt, ~1.03 scale, z-index 40, deeper shadow
        page.mouse.move(cx + 4, cy)
        assert item.evaluate("el => el.classList.contains('dragging')") is True
        # Wait for the 130ms ease-out transform transition to finish
        time.sleep(0.2)

        drag_css = item.evaluate(
            """el => {
                const s = getComputedStyle(el);
                return {
                    transform: s.transform,
                    zIndex: parseInt(s.zIndex, 10),
                    boxShadow: s.boxShadow,
                    cursor: s.cursor,
                };
            }"""
        )
        angle_deg, scale = _decompose_transform(drag_css["transform"])
        assert angle_deg == pytest.approx(1.5, abs=0.1)
        assert scale == pytest.approx(1.03, abs=0.01)
        assert expected_base_z < drag_css["zIndex"] < 50
        assert drag_css["zIndex"] == 40
        assert drag_css["cursor"] == "grabbing"
        assert drag_css["boxShadow"] != resting["boxShadow"]

        # 3. mouseup removes .dragging
        page.mouse.up(button="left")
        assert item.evaluate("el => el.classList.contains('dragging')") is False

        # 4. Selected item preserves #cc1a00 (--border-selection) ring during .dragging
        box2 = item.bounding_box()
        assert box2 is not None
        cx2 = box2["x"] + box2["width"] / 2
        cy2 = box2["y"] + box2["height"] / 2
        page.mouse.click(cx2, cy2)
        assert item.evaluate("el => el.classList.contains('selected')") is True
        time.sleep(0.2)
        selected_shadow = item.evaluate("el => getComputedStyle(el).boxShadow")
        assert "rgb(204, 26, 0)" in selected_shadow

        page.mouse.move(cx2, cy2)
        page.mouse.down(button="left")
        page.mouse.move(cx2 + 10, cy2)
        assert item.evaluate("el => el.classList.contains('selected') && el.classList.contains('dragging')") is True
        time.sleep(0.2)
        selected_drag_shadow = item.evaluate("el => getComputedStyle(el).boxShadow")
        assert "rgb(204, 26, 0)" in selected_drag_shadow
        assert selected_drag_shadow != selected_shadow
        page.mouse.up(button="left")
        assert item.evaluate("el => el.classList.contains('dragging')") is False

        # 5. Touch threshold: <= 5px does NOT apply .dragging; > 5px DOES apply .dragging; touchend removes it
        touch_result = page.evaluate(
            """async selector => {
                const el = document.querySelector(selector);
                const rect = el.getBoundingClientRect();
                const x0 = rect.left + rect.width / 2;
                const y0 = rect.top + rect.height / 2;
                const makeTouch = (x, y) => new Touch({
                    identifier: 1,
                    target: el,
                    clientX: x,
                    clientY: y,
                    pageX: x,
                    pageY: y,
                });

                const tStart = makeTouch(x0, y0);
                el.dispatchEvent(new TouchEvent('touchstart', {
                    bubbles: true,
                    cancelable: true,
                    touches: [tStart],
                    targetTouches: [tStart],
                    changedTouches: [tStart],
                }));

                const tWithin = makeTouch(x0 + 5, y0);
                document.dispatchEvent(new TouchEvent('touchmove', {
                    bubbles: true,
                    cancelable: true,
                    touches: [tWithin],
                    targetTouches: [tWithin],
                    changedTouches: [tWithin],
                }));
                const duringWithin = el.classList.contains('dragging');

                const tPast = makeTouch(x0 + 6, y0);
                document.dispatchEvent(new TouchEvent('touchmove', {
                    bubbles: true,
                    cancelable: true,
                    touches: [tPast],
                    targetTouches: [tPast],
                    changedTouches: [tPast],
                }));
                const duringPast = el.classList.contains('dragging');
                await new Promise(r => setTimeout(r, 200));
                const dragTransform = getComputedStyle(el).transform;
                const dragZ = parseInt(getComputedStyle(el).zIndex, 10);

                document.dispatchEvent(new TouchEvent('touchend', {
                    bubbles: true,
                    cancelable: true,
                    touches: [],
                    targetTouches: [],
                    changedTouches: [tPast],
                }));
                const afterEnd = el.classList.contains('dragging');

                // Also verify touchcancel clears .dragging cleanly
                const tStart2 = makeTouch(x0, y0);
                el.dispatchEvent(new TouchEvent('touchstart', {
                    bubbles: true,
                    cancelable: true,
                    touches: [tStart2],
                    targetTouches: [tStart2],
                    changedTouches: [tStart2],
                }));
                const tPast2 = makeTouch(x0 + 8, y0);
                document.dispatchEvent(new TouchEvent('touchmove', {
                    bubbles: true,
                    cancelable: true,
                    touches: [tPast2],
                    targetTouches: [tPast2],
                    changedTouches: [tPast2],
                }));
                const duringSecond = el.classList.contains('dragging');
                document.dispatchEvent(new TouchEvent('touchcancel', {
                    bubbles: true,
                    cancelable: true,
                    touches: [],
                    targetTouches: [],
                    changedTouches: [tPast2],
                }));
                const afterCancel = el.classList.contains('dragging');

                return { duringWithin, duringPast, dragTransform, dragZ, afterEnd, duringSecond, afterCancel };
            }""",
            item_selector,
        )
        assert touch_result["duringWithin"] is False
        assert touch_result["duringPast"] is True
        t_angle, t_scale = _decompose_transform(touch_result["dragTransform"])
        assert t_angle == pytest.approx(1.5, abs=0.1)
        assert t_scale == pytest.approx(1.03, abs=0.01)
        assert touch_result["dragZ"] == 40
        assert touch_result["afterEnd"] is False
        assert touch_result["duringSecond"] is True
        assert touch_result["afterCancel"] is False
    finally:
        page.context.close()

    # 6. prefers-reduced-motion: reduce disables transition and tilt/scale transform on .dragging
    rm_page = _open_editor_page(browser, live_server, seed, reduced_motion="reduce")
    try:
        rm_target_id = seed["cards"][0]["id"] if item_selector == ".card" else seed["note"]["id"]
        rm_item = rm_page.locator(f"{item_selector}[data-id='{rm_target_id}']")
        rm_box = rm_item.bounding_box()
        assert rm_box is not None
        rx = rm_box["x"] + rm_box["width"] / 2
        ry = rm_box["y"] + rm_box["height"] / 2
        rm_page.mouse.move(rx, ry)
        rm_page.mouse.down(button="left")
        rm_page.mouse.move(rx + 12, ry)
        rm_css = rm_item.evaluate(
            """el => ({
                hasDragging: el.classList.contains('dragging'),
                transitionDuration: getComputedStyle(el).transitionDuration,
                transform: getComputedStyle(el).transform,
                zIndex: parseInt(getComputedStyle(el).zIndex, 10),
            })"""
        )
        assert rm_css["hasDragging"] is True
        assert rm_css["transitionDuration"] == "0s"
        assert rm_css["transform"] == "none"
        assert rm_css["zIndex"] == 40
        rm_page.mouse.up(button="left")
    finally:
        rm_page.context.close()


def test_export_strips_spotlight_and_drag_ui_state(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        pt = _get_yarn_probe_point(page, index=0, perp_offset=0.0)
        page.mouse.move(pt["x"], pt["y"])
        page.wait_for_function(
            "() => document.getElementById('board').classList.contains('yarn-spotlight')",
            timeout=1000,
        )
        # Allow the ~160ms dimming CSS transitions to complete before reading final computed styles
        time.sleep(0.24)
        cleanup = page.evaluate(
            """async () => {
                const { buildExportStage, computeExportBounds } = await import('/static/js/export.js');
                document.querySelector('.card').classList.add('dragging', 'selected');
                const stage = buildExportStage(computeExportBounds(), false, 1);
                return {
                    yarnSpotlight: stage.querySelectorAll('.yarn-spotlight').length,
                    spotlightConnected: stage.querySelectorAll('.spotlight-connected').length,
                    yarnHovered: stage.querySelectorAll('.yarn-hovered').length,
                    dragging: stage.querySelectorAll('.dragging').length,
                    selected: stage.querySelectorAll('.selected').length,
                    yarnHit: stage.querySelectorAll('.yarn-hit').length,
                    yarnLine: stage.querySelectorAll('.yarn-line').length,
                };
            }"""
        )
        assert cleanup["yarnSpotlight"] == 0
        assert cleanup["spotlightConnected"] == 0
        assert cleanup["yarnHovered"] == 0
        assert cleanup["dragging"] == 0
        assert cleanup["selected"] == 0
        assert cleanup["yarnHit"] == 0
        assert cleanup["yarnLine"] == 2
    finally:
        page.context.close()


def _canvas_stack_order(page: Page) -> list[str]:
    """Return ordered list of 'card:<id>' / 'note:<id>' children of #canvas before #connections-svg."""
    return page.evaluate(
        """() => {
            const canvas = document.getElementById('canvas');
            const svg = document.getElementById('connections-svg');
            const order = [];
            for (const child of canvas.children) {
                if (child === svg) break;
                if (child.classList.contains('card')) {
                    order.push('card:' + child.dataset.id);
                } else if (child.classList.contains('note')) {
                    order.push('note:' + child.dataset.id);
                }
            }
            return order;
        }"""
    )


def test_unified_drag_to_front_stacking_and_persistence(
    browser: Browser, live_server: str, client: Any
) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "detective_stack", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)
    headers = auth_cookie_header(token)

    board_id = client.post(
        "/api/boards", json={"name": "Stacking Case"}, headers=headers
    ).get_json()["id"]

    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card A", "pos_x": "160", "pos_y": "160"},
        headers=headers,
    ).get_json()
    n1 = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Note B", "pos_x": 380, "pos_y": 340},
        headers=headers,
    ).get_json()
    c2 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card C", "pos_x": "600", "pos_y": "160"},
        headers=headers,
    ).get_json()
    client.post(
        "/api/connections",
        json={"card_id_1": c1["id"], "card_id_2": c2["id"]},
        headers=headers,
    )

    seed = {"token": token, "board_id": board_id}
    page = _open_editor_page(browser, live_server, seed)
    try:
        # Initial order matches creation z_index: c1(1), n1(2), c2(3)
        assert _canvas_stack_order(page) == [
            f"card:{c1['id']}",
            f"note:{n1['id']}",
            f"card:{c2['id']}",
        ]

        # Both .card and .note share resting CSS z-index 10 and never set inline style.zIndex
        css_check = page.evaluate(
            """() => {
                const items = [...document.querySelectorAll('#canvas .card, #canvas .note')];
                return {
                    computedZ: items.map(el => parseInt(getComputedStyle(el).zIndex, 10)),
                    inlineZ: items.map(el => el.style.zIndex),
                    svgZ: parseInt(getComputedStyle(document.getElementById('connections-svg')).zIndex, 10),
                };
            }"""
        )
        assert css_check["computedZ"] == [10, 10, 10]
        assert css_check["inlineZ"] == ["", "", ""]
        assert css_check["svgZ"] == 50

        # Simple click on Card A selects it without altering stacking order
        card_a = page.locator(f".card[data-id='{c1['id']}']")
        box_a = card_a.bounding_box()
        assert box_a is not None
        page.mouse.click(box_a["x"] + box_a["width"] / 2, box_a["y"] + box_a["height"] / 2)
        assert card_a.evaluate("el => el.classList.contains('selected')") is True
        assert _canvas_stack_order(page) == [
            f"card:{c1['id']}",
            f"note:{n1['id']}",
            f"card:{c2['id']}",
        ]

        # Drag Note B -> moves to front above Card C
        note_b = page.locator(f".note[data-id='{n1['id']}']")
        box_b = note_b.bounding_box()
        assert box_b is not None
        bx = box_b["x"] + box_b["width"] / 2
        by = box_b["y"] + box_b["height"] / 2
        with page.expect_response(lambda r: f"/api/notes/{n1['id']}" in r.url and r.request.method == "PUT"):
            page.mouse.move(bx, by)
            page.mouse.down(button="left")
            page.mouse.move(bx + 25, by + 10)
            assert _canvas_stack_order(page) == [
                f"card:{c1['id']}",
                f"card:{c2['id']}",
                f"note:{n1['id']}",
            ]
            page.mouse.up(button="left")

        z_after_first_drag = int(note_b.get_attribute("data-z-index") or "0")
        assert z_after_first_drag == 4

        # Wait past dblclick window so the second drag does not open note edit mode
        time.sleep(0.4)

        # Dragging Note B again while already sole top item does NOT increment z_index
        box_b2 = note_b.bounding_box()
        assert box_b2 is not None
        bx2 = box_b2["x"] + box_b2["width"] / 2
        by2 = box_b2["y"] + box_b2["height"] / 2
        with page.expect_response(lambda r: f"/api/notes/{n1['id']}" in r.url and r.request.method == "PUT"):
            page.mouse.move(bx2, by2)
            page.mouse.down(button="left")
            page.mouse.move(bx2 + 15, by2 + 10)
            page.mouse.up(button="left")
        assert int(note_b.get_attribute("data-z-index") or "0") == z_after_first_drag

        # Drag Card A -> moves to front above Note B
        box_a2 = card_a.bounding_box()
        assert box_a2 is not None
        ax = box_a2["x"] + box_a2["width"] / 2
        ay = box_a2["y"] + box_a2["height"] / 2
        with page.expect_response(lambda r: f"/api/cards/{c1['id']}" in r.url and r.request.method == "PUT"):
            page.mouse.move(ax, ay)
            page.mouse.down(button="left")
            page.mouse.move(ax + 30, ay + 15)
            page.mouse.up(button="left")

        expected_final_order = [
            f"card:{c2['id']}",
            f"note:{n1['id']}",
            f"card:{c1['id']}",
        ]
        assert _canvas_stack_order(page) == expected_final_order
    finally:
        page.context.close()

    # Reload board in a fresh context -> exact stacking order is persisted
    reloaded = _open_editor_page(browser, live_server, seed)
    try:
        assert _canvas_stack_order(reloaded) == expected_final_order
    finally:
        reloaded.context.close()


def test_shared_view_and_export_preserve_z_index_stacking_order(
    browser: Browser, live_server: str, client: Any
) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "detective_shared_stack", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)
    headers = auth_cookie_header(token)

    board_id = client.post(
        "/api/boards", json={"name": "Shared Stack Case"}, headers=headers
    ).get_json()["id"]

    c1 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card 1", "pos_x": "160", "pos_y": "160"},
        headers=headers,
    ).get_json()
    n1 = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Note 1", "pos_x": 200, "pos_y": 180},
        headers=headers,
    ).get_json()
    c2 = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card 2", "pos_x": "240", "pos_y": "200"},
        headers=headers,
    ).get_json()
    client.post(
        "/api/connections",
        json={"card_id_1": c1["id"], "card_id_2": c2["id"]},
        headers=headers,
    )

    # Reorder via API: c2(z=1), n1(z=2), c1(z=5)
    assert client.put(f"/api/cards/{c2['id']}", json={"z_index": 1}, headers=headers).status_code == 200
    assert client.put(f"/api/notes/{n1['id']}", json={"z_index": 2}, headers=headers).status_code == 200
    assert client.put(f"/api/cards/{c1['id']}", json={"z_index": 5}, headers=headers).status_code == 200

    share_token = client.post(f"/api/boards/{board_id}/share", headers=headers).get_json()["share_token"]
    expected_order = [
        f"card:{c2['id']}",
        f"note:{n1['id']}",
        f"card:{c1['id']}",
    ]

    # 1. Read-only shared board renders interleaved order
    shared_page = _open_shared_page(browser, live_server, {"share_token": share_token})
    try:
        assert _canvas_stack_order(shared_page) == expected_order
        shared_z = shared_page.evaluate(
            """() => [...document.querySelectorAll('#canvas .card, #canvas .note')].map(
                el => parseInt(getComputedStyle(el).zIndex, 10)
            )"""
        )
        assert shared_z == [10, 10, 10]
    finally:
        shared_page.context.close()

    # 2. Export stage preserves exact interleaved stacking order in cloned canvas DOM
    editor_page = _open_editor_page(browser, live_server, {"token": token, "board_id": board_id})
    try:
        export_order = editor_page.evaluate(
            """async () => {
                const { buildExportStage, computeExportBounds } = await import('/static/js/export.js');
                const stage = buildExportStage(computeExportBounds(), false, 1);
                const clonedCanvas = stage.firstElementChild;
                const order = [];
                for (const child of clonedCanvas.children) {
                    if (child.tagName.toLowerCase() === 'svg') break;
                    if (child.classList.contains('card')) {
                        order.push('card:' + child.dataset.id);
                    } else if (child.classList.contains('note')) {
                        order.push('note:' + child.dataset.id);
                    }
                }
                return order;
            }"""
        )
        assert export_order == expected_order
    finally:
        editor_page.context.close()


def test_header_board_actions_and_responsive_overflow(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        # 1. Board actions live inside #auth-header, not #toolbar, with SVG icons and no emojis
        info = page.evaluate(
            """() => {
                const ids = ['share-btn', 'collaborate-btn', 'export-btn', 'help-btn'];
                const header = document.getElementById('auth-header');
                const toolbar = document.getElementById('toolbar');
                return {
                    allInHeader: ids.every(id => header.contains(document.getElementById(id))),
                    noneInToolbar: ids.every(id => !toolbar.contains(document.getElementById(id))),
                    allHaveSvg: ids.every(id => Boolean(document.getElementById(id).querySelector('svg'))),
                    shareActive: document.getElementById('share-btn').classList.contains('share-btn-active'),
                    shareLabel: document.querySelector('#share-btn .btn-label').textContent.trim(),
                    shareBannerVisible:
                        getComputedStyle(document.getElementById('share-url-banner')).display !== 'none',
                    overflowHiddenOnDesktop:
                        getComputedStyle(document.getElementById('board-actions-overflow-btn')).display === 'none',
                };
            }"""
        )
        assert info["allInHeader"] is True
        assert info["noneInToolbar"] is True
        assert info["allHaveSvg"] is True
        assert info["shareActive"] is True
        assert info["shareLabel"] == "Stop sharing"
        assert info["shareBannerVisible"] is True
        assert info["overflowHiddenOnDesktop"] is True

        # 2. Narrow viewport collapses header board actions into overflow menu
        page.set_viewport_size({"width": 820, "height": 800})
        overflow_state = page.evaluate(
            """() => ({
                btnVisible: getComputedStyle(document.getElementById('board-actions-overflow-btn')).display !== 'none',
                menuHidden: getComputedStyle(document.getElementById('board-actions-menu')).display === 'none',
                noHorizontalOverflow:
                    document.getElementById('auth-header').scrollWidth
                    <= document.getElementById('auth-header').clientWidth + 1,
            })"""
        )
        assert overflow_state["btnVisible"] is True
        assert overflow_state["menuHidden"] is True
        assert overflow_state["noHorizontalOverflow"] is True

        # Click overflow toggle -> opens dropdown
        page.click("#board-actions-overflow-btn")
        assert page.evaluate("document.getElementById('board-actions-menu').classList.contains('open')") is True
        assert page.get_attribute("#board-actions-overflow-btn", "aria-expanded") == "true"

        # Escape closes dropdown
        page.keyboard.press("Escape")
        assert page.evaluate("document.getElementById('board-actions-menu').classList.contains('open')") is False
        assert page.get_attribute("#board-actions-overflow-btn", "aria-expanded") == "false"

        # Re-open and click outside -> closes dropdown
        page.click("#board-actions-overflow-btn")
        assert page.evaluate("document.getElementById('board-actions-menu').classList.contains('open')") is True
        page.mouse.click(400, 400)
        assert page.evaluate("document.getElementById('board-actions-menu').classList.contains('open')") is False
    finally:
        page.context.close()


def test_compact_creation_dock_and_contextual_selection_pill(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    c1, c2, c3, _c4 = seed["cards"]
    note = seed["note"]
    page = _open_editor_page(browser, live_server, seed)
    try:
        # Close left menu so it doesn't cover cards
        page.click("#menu-toggle")

        # 1. #toolbar only holds Card & Note with SVG icons and fixed compact dimensions
        dock_info = page.evaluate(
            """() => {
                const tb = document.getElementById('toolbar');
                const buttons = [...tb.querySelectorAll('button')];
                const style = getComputedStyle(tb);
                return {
                    buttonIds: buttons.map(b => b.id),
                    allHaveSvg: buttons.every(b => Boolean(b.querySelector('svg'))),
                    labels: buttons.map(b => b.textContent.trim()),
                    opacity: parseFloat(style.opacity),
                    filter: style.filter,
                    zIndex: parseInt(style.zIndex, 10),
                    selectionBarVisible: document.getElementById('selection-bar').classList.contains('visible'),
                };
            }"""
        )
        assert dock_info["buttonIds"] == [
            "add-card-btn",
            "add-note-btn",
            "add-symbol-btn",
        ]
        assert dock_info["allHaveSvg"] is True
        assert dock_info["labels"] == ["Card", "Note", "Symbol"]
        assert dock_info["opacity"] == pytest.approx(1.0)
        assert dock_info["filter"] == "none"
        assert dock_info["zIndex"] >= 200
        assert dock_info["selectionBarVisible"] is False

        box_0 = page.locator("#toolbar").bounding_box()
        assert box_0 is not None
        assert 260 <= box_0["width"] <= 320

        def _sel_state() -> dict[str, Any]:
            return page.evaluate(
                """() => {
                    const bar = document.getElementById('selection-bar');
                    const isVis = (id) => getComputedStyle(document.getElementById(id)).display !== 'none';
                    return {
                        visible: bar.classList.contains('visible'),
                        count: document.getElementById('selection-count').textContent.trim(),
                        edit: isVis('edit-selected-btn'),
                        connect: isVis('connect-btn'),
                        disconnect: isVis('disconnect-btn'),
                        del: isVis('delete-selected-btn'),
                        zIndex: parseInt(getComputedStyle(bar).zIndex, 10),
                        barBottom: bar.getBoundingClientRect().bottom,
                        toolbarTop: document.getElementById('toolbar').getBoundingClientRect().top,
                    };
                }"""
            )

        # 2. Select 1 card -> Edit + Delete, zero layout shift on #toolbar
        page.click(f".card[data-id='{c1['id']}']")
        st_1card = _sel_state()
        assert st_1card["visible"] is True
        assert st_1card["count"] == "1 selected"
        assert st_1card["edit"] is True
        assert st_1card["del"] is True
        assert st_1card["connect"] is False
        assert st_1card["disconnect"] is False
        assert st_1card["zIndex"] >= 200
        assert st_1card["barBottom"] <= st_1card["toolbarTop"]
        assert page.locator("#toolbar").bounding_box() == box_0

        # 3. Shift-select connected card c2 -> Disconnect + Delete
        page.click(f".card[data-id='{c2['id']}']", modifiers=["Shift"])
        st_2conn = _sel_state()
        assert st_2conn["visible"] is True
        assert st_2conn["count"] == "2 selected"
        assert st_2conn["edit"] is False
        assert st_2conn["connect"] is False
        assert st_2conn["disconnect"] is True
        assert st_2conn["del"] is True
        assert page.locator("#toolbar").bounding_box() == box_0

        # 4. Clear selection via '×' button
        page.click("#deselect-btn")
        assert _sel_state()["visible"] is False
        assert page.locator("#toolbar").bounding_box() == box_0

        # 5. Select 2 unconnected cards (c1 + c3) -> Connect + Delete
        page.click(f".card[data-id='{c1['id']}']")
        # Click away from the vertical yarn line running down c3's center
        page.click(
            f".card[data-id='{c3['id']}']",
            modifiers=["Shift"],
            position={"x": 24, "y": 40},
        )
        st_2unconn = _sel_state()
        assert st_2unconn["visible"] is True
        assert st_2unconn["count"] == "2 selected"
        assert st_2unconn["connect"] is True
        assert st_2unconn["disconnect"] is False
        assert st_2unconn["del"] is True
        assert page.locator("#toolbar").bounding_box() == box_0

        # 6. Select 1 note -> Delete only
        page.click(f".note[data-id='{note['id']}']")
        st_note = _sel_state()
        assert st_note["visible"] is True
        assert st_note["count"] == "1 selected"
        assert st_note["edit"] is False
        assert st_note["connect"] is False
        assert st_note["disconnect"] is False
        assert st_note["del"] is True
        assert page.locator("#toolbar").bounding_box() == box_0
    finally:
        page.context.close()


def test_harmonized_hud_controls_editor_and_shared(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)

    # 1. Editor view: #menu-toggle and #reset-pan-btn use SVG icons, Dark Espresso Glass, and .has-share-banner offset
    page = _open_editor_page(browser, live_server, seed)
    try:
        # Pan canvas away from fitted view to reveal #reset-pan-btn (Fit)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX += 120;
                vp.viewport.panY += 60;
                vp.updateTransform();
            }"""
        )
        hud = page.evaluate(
            """() => {
                const mt = document.getElementById('menu-toggle');
                const rp = document.getElementById('reset-pan-btn');
                const mtStyle = getComputedStyle(mt);
                const rpStyle = getComputedStyle(rp);
                return {
                    mtHasSvg: Boolean(mt.querySelector('svg')),
                    rpHasSvg: Boolean(rp.querySelector('svg')),
                    mtText: mt.textContent.trim(),
                    rpText: rp.textContent.trim(),
                    mtBlur: mtStyle.backdropFilter || mtStyle.webkitBackdropFilter || '',
                    rpBlur: rpStyle.backdropFilter || rpStyle.webkitBackdropFilter || '',
                    mtTop: mtStyle.top,
                    rpTop: rpStyle.top,
                    rpDisplay: rpStyle.display,
                };
            }"""
        )
        assert hud["mtHasSvg"] is True
        assert hud["rpHasSvg"] is True
        assert hud["mtText"] == "Boards"
        assert hud["rpText"] == "Fit"
        assert "blur" in hud["mtBlur"]
        assert "blur" in hud["rpBlur"]
        # Seeded board is shared so .has-share-banner shifts both to top: 94px
        assert hud["mtTop"] == "94px"
        assert hud["rpTop"] == "94px"
        assert hud["rpDisplay"] in ("flex", "inline-flex")

        # Panning completely off-content switches the Fit button to "Back to board" (.is-lost)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = -20000;
                vp.viewport.panY = -20000;
                vp.updateTransform();
            }"""
        )
        lost_hud = page.evaluate(
            """() => {
                const rp = document.getElementById('reset-pan-btn');
                return {
                    text: rp.textContent.trim(),
                    isLost: rp.classList.contains('is-lost'),
                    display: getComputedStyle(rp).display,
                };
            }"""
        )
        assert lost_hud["isLost"] is True
        assert lost_hud["text"] == "Back to board"
        assert lost_hud["display"] in ("flex", "inline-flex")

        # Clicking Fit re-centers all cards and hides the button again
        page.click("#reset-pan-btn")
        assert page.evaluate("getComputedStyle(document.getElementById('reset-pan-btn')).display") == "none"
    finally:
        page.context.close()

    # 2. Shared view: #reset-pan-btn (Fit) also uses SVG icon and Dark Espresso Glass
    shared_page = _open_shared_page(browser, live_server, seed)
    try:
        shared_page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX += 120;
                vp.viewport.panY += 60;
                vp.updateTransform();
            }"""
        )
        shared_hud = shared_page.evaluate(
            """() => {
                const rp = document.getElementById('reset-pan-btn');
                const s = getComputedStyle(rp);
                return {
                    hasSvg: Boolean(rp.querySelector('svg')),
                    text: rp.textContent.trim(),
                    blur: s.backdropFilter || s.webkitBackdropFilter || '',
                    display: s.display,
                    top: s.top,
                };
            }"""
        )
        assert shared_hud["hasSvg"] is True
        assert shared_hud["text"] == "Fit"
        assert "blur" in shared_hud["blur"]
        assert shared_hud["display"] in ("flex", "inline-flex")
        assert shared_hud["top"] == "60px"

        shared_page.click("#reset-pan-btn")
        assert shared_page.evaluate("getComputedStyle(document.getElementById('reset-pan-btn')).display") == "none"
    finally:
        shared_page.context.close()


def test_mobile_pinch_zoom_pivot_and_card_handoff(
    browser: Browser, live_server: str, client: Any
) -> None:
    """Two-finger pinch keeps the world point under the fingers fixed even when panned,
    and works even when initiated over a card."""
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        result = page.evaluate(
            """async () => {
                const { viewport, updateTransform } = await import('/static/js/viewport.js');
                const board = document.getElementById('board');
                const card = document.querySelector('.card');
                const rect = board.getBoundingClientRect();

                // Start from a non-zero pan offset (where the old formula drifted severely)
                viewport.panX = -300;
                viewport.panY = -200;
                viewport.zoom = 1;
                updateTransform();

                const midX = rect.left + 250;
                const midY = rect.top + 300;
                // World point under the midpoint before pinch
                const worldXBefore = (midX - rect.left - viewport.panX) / viewport.zoom;
                const worldYBefore = (midY - rect.top - viewport.panY) / viewport.zoom;

                const makeTouch = (id, target, x, y) => new Touch({
                    identifier: id,
                    target,
                    clientX: x,
                    clientY: y,
                    pageX: x,
                    pageY: y,
                });

                // Start pinch with finger 1 on a card and finger 2 on the board (100px apart)
                const t1Start = makeTouch(1, card, midX - 50, midY);
                const t2Start = makeTouch(2, board, midX + 50, midY);
                card.dispatchEvent(new TouchEvent('touchstart', {
                    bubbles: true, cancelable: true,
                    touches: [t1Start, t2Start],
                    targetTouches: [t1Start],
                    changedTouches: [t2Start],
                }));

                // Spread fingers to 200px apart (2x zoom) and shift midpoint by (+20, -15)
                const newMidX = midX + 20;
                const newMidY = midY - 15;
                const t1Move = makeTouch(1, card, newMidX - 100, newMidY);
                const t2Move = makeTouch(2, board, newMidX + 100, newMidY);
                card.dispatchEvent(new TouchEvent('touchmove', {
                    bubbles: true, cancelable: true,
                    touches: [t1Move, t2Move],
                    targetTouches: [t1Move],
                    changedTouches: [t1Move, t2Move],
                }));

                // Where does the original world point now appear on screen?
                const screenXAfter = rect.left + viewport.panX + worldXBefore * viewport.zoom;
                const screenYAfter = rect.top + viewport.panY + worldYBefore * viewport.zoom;

                card.dispatchEvent(new TouchEvent('touchend', {
                    bubbles: true, cancelable: true,
                    touches: [],
                    targetTouches: [],
                    changedTouches: [t1Move, t2Move],
                }));

                return {
                    zoom: viewport.zoom,
                    errX: Math.abs(screenXAfter - newMidX),
                    errY: Math.abs(screenYAfter - newMidY),
                };
            }"""
        )
        assert result["zoom"] == pytest.approx(2.0, abs=0.01)
        assert result["errX"] < 0.5
        assert result["errY"] < 0.5
    finally:
        page.context.close()


def test_new_item_placement_centered_and_cascading(
    browser: Browser, live_server: str, client: Any
) -> None:
    """Toolbar-created cards and notes spawn centered in the safe viewport and
    cascade deterministically when consecutive items are created without moving."""
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        # Pan to a clean empty area so we test centering + cascade cleanly
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = -3000;
                vp.viewport.panY = -3000;
                vp.viewport.zoom = 1;
                vp.updateTransform();
            }"""
        )

        # Create 2 consecutive cards via toolbar
        for title in ("Centered Card 1", "Centered Card 2"):
            page.click("#add-card-btn")
            page.fill("#card-title", title)
            page.click("#card-form button[type='submit']")
            page.wait_for_function(
                f"() => Array.from(document.querySelectorAll('.card-title')).some(el => el.textContent === {title!r})"
            )

        # Create a note via toolbar in the same view
        page.click("#add-note-btn")
        page.fill("#note-content", "Centered Note 1")
        page.click("#note-form button[type='submit']")
        page.wait_for_function(
            "() => Array.from(document.querySelectorAll('.note-text')).some(el => el.textContent === 'Centered Note 1')"
        )

        positions = page.evaluate(
            """() => {
                const boardRect = document.getElementById('board').getBoundingClientRect();
                const headerBottom = document.getElementById('auth-header').getBoundingClientRect().bottom;
                const toolbarTop = document.getElementById('toolbar').getBoundingClientRect().top;
                const byTitle = (t) => {
                    const titleEl = Array.from(document.querySelectorAll('.card-title'))
                        .find(el => el.textContent === t);
                    const cardEl = titleEl.closest('.card');
                    return {
                        x: parseFloat(cardEl.style.left),
                        y: parseFloat(cardEl.style.top),
                        rect: cardEl.getBoundingClientRect(),
                    };
                };
                const noteEl = Array.from(document.querySelectorAll('.note'))
                    .find(el => el.textContent.includes('Centered Note 1'));
                return {
                    boardW: boardRect.width,
                    headerBottom,
                    toolbarTop,
                    c1: byTitle('Centered Card 1'),
                    c2: byTitle('Centered Card 2'),
                    n1: {
                        x: parseFloat(noteEl.style.left),
                        y: parseFloat(noteEl.style.top),
                        rect: noteEl.getBoundingClientRect(),
                    },
                };
            }"""
        )

        # First card is inside the safe viewport bounds (below header, above toolbar, within horizontal bounds)
        assert positions["c1"]["rect"]["left"] >= 0
        assert positions["c1"]["rect"]["right"] <= positions["boardW"]
        assert positions["c1"]["rect"]["top"] >= positions["headerBottom"]
        assert positions["c1"]["rect"]["bottom"] <= positions["toolbarTop"]

        # Second card cascades deterministically by (+28, +28)
        assert positions["c2"]["x"] - positions["c1"]["x"] == 28
        assert positions["c2"]["y"] - positions["c1"]["y"] == 28

        # Note is also inside the safe viewport bounds
        assert positions["n1"]["rect"]["left"] >= 0
        assert positions["n1"]["rect"]["right"] <= positions["boardW"]
        assert positions["n1"]["rect"]["top"] >= positions["headerBottom"]
    finally:
        page.context.close()


def _close_menu_if_open(page: Page) -> None:
    if page.evaluate("document.getElementById('menu').classList.contains('open')"):
        page.click("#menu-toggle")


def _drag_resize_handle(
    page: Page,
    item_selector: str,
    corner: str,
    dx: float,
    dy: float,
    *,
    release: bool = True,
) -> None:
    handle = page.locator(f"{item_selector} > .resize-handle.resize-{corner}")
    box = handle.bounding_box()
    assert box is not None
    hx = box["x"] + box["width"] / 2
    hy = box["y"] + box["height"] / 2
    page.mouse.move(hx, hy)
    page.mouse.down(button="left")
    page.mouse.move(hx + dx, hy + dy)
    if release:
        page.mouse.up(button="left")


def _read_item_geometry(page: Page, item_selector: str) -> dict[str, Any]:
    return page.evaluate(
        """selector => {
            const el = document.querySelector(selector);
            return {
                left: parseFloat(el.style.left),
                top: parseFloat(el.style.top),
                width: el.offsetWidth,
                height: el.offsetHeight,
                styleWidth: el.style.width,
                styleMinHeight: el.style.minHeight,
                hasCustomHeight: el.classList.contains('has-custom-height'),
                isResizing: el.classList.contains('resizing'),
            };
        }""",
        item_selector,
    )


@pytest.mark.parametrize("kind", ["card", "note"])
def test_corner_resize_anchoring_and_selection_indicators(
    browser: Browser, live_server: str, client: Any, kind: str
) -> None:
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        _close_menu_if_open(page)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = 160;
                vp.viewport.panY = 80;
                vp.viewport.zoom = 1;
                vp.updateTransform();
            }"""
        )

        item_id = seed["cards"][0]["id"] if kind == "card" else seed["note"]["id"]
        item_selector = f".{kind}[data-id='{item_id}']"
        endpoint = f"/api/{kind}s/{item_id}"

        # 1. Visual corner indicators are hidden by default and become visible when .selected is applied
        unselected_opacities = page.evaluate(
            """selector => [...document.querySelectorAll(`${selector} > .resize-handle`)].map(
                h => parseFloat(getComputedStyle(h, '::after').opacity)
            )""",
            item_selector,
        )
        assert len(unselected_opacities) == 4
        assert all(op == pytest.approx(0.0) for op in unselected_opacities)

        item_box = page.locator(item_selector).bounding_box()
        assert item_box is not None
        page.mouse.click(item_box["x"] + item_box["width"] / 2, item_box["y"] + item_box["height"] / 2)
        assert page.locator(item_selector).evaluate("el => el.classList.contains('selected')") is True
        page.wait_for_function(
            """selector => [...document.querySelectorAll(`${selector} > .resize-handle`)].every(
                h => parseFloat(getComputedStyle(h, '::after').opacity) >= 0.99
            )""",
            arg=item_selector,
            timeout=1000,
        )

        # 2. Dragging .resize-se increases width & height while keeping pos_x/pos_y anchored
        before_se = _read_item_geometry(page, item_selector)
        with page.expect_response(lambda r: endpoint in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, item_selector, "se", 60, 50)
        after_se = _read_item_geometry(page, item_selector)

        assert after_se["left"] == pytest.approx(before_se["left"], abs=0.5)
        assert after_se["top"] == pytest.approx(before_se["top"], abs=0.5)
        assert after_se["width"] == before_se["width"] + 60
        assert after_se["height"] == before_se["height"] + 50
        assert after_se["hasCustomHeight"] is True
        assert after_se["isResizing"] is False

        # 3. Dragging .resize-nw changes width/height AND updates pos_x/pos_y so bottom-right stays anchored
        before_nw = _read_item_geometry(page, item_selector)
        bottom_right_x = before_nw["left"] + before_nw["width"]
        bottom_right_y = before_nw["top"] + before_nw["height"]

        with page.expect_response(lambda r: endpoint in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, item_selector, "nw", -30, -25)
        after_nw = _read_item_geometry(page, item_selector)

        assert after_nw["width"] == before_nw["width"] + 30
        assert after_nw["height"] == before_nw["height"] + 25
        assert after_nw["left"] == pytest.approx(before_nw["left"] - 30, abs=0.5)
        assert after_nw["top"] == pytest.approx(before_nw["top"] - 25, abs=0.5)
        assert after_nw["left"] + after_nw["width"] == pytest.approx(bottom_right_x, abs=0.5)
        assert after_nw["top"] + after_nw["height"] == pytest.approx(bottom_right_y, abs=0.5)
    finally:
        page.context.close()


def test_corner_resize_zoom_awareness(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        _close_menu_if_open(page)
        zoom = 0.5
        page.evaluate(
            """async zoom => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = 120;
                vp.viewport.panY = 80;
                vp.viewport.zoom = zoom;
                vp.updateTransform();
            }""",
            zoom,
        )

        card_id = seed["cards"][0]["id"]
        card_selector = f".card[data-id='{card_id}']"
        before = _read_item_geometry(page, card_selector)

        # Drag 40px right and 30px down in screen coordinates -> +80px width and +60px height in canvas coords
        with page.expect_response(lambda r: f"/api/cards/{card_id}" in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, card_selector, "se", 40, 30)

        after = _read_item_geometry(page, card_selector)
        assert after["width"] == before["width"] + round(40 / zoom)
        assert after["height"] == before["height"] + round(30 / zoom)
        assert after["left"] == pytest.approx(before["left"], abs=0.5)
        assert after["top"] == pytest.approx(before["top"], abs=0.5)
    finally:
        page.context.close()


def test_card_resize_keeps_yarn_pins_aligned(
    browser: Browser, live_server: str, client: Any
) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "detective_yarn_resize", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)
    headers = auth_cookie_header(token)

    board_id = client.post(
        "/api/boards", json={"name": "Yarn Pin Alignment"}, headers=headers
    ).get_json()["id"]

    c_center = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Center Pin", "pos_x": "120", "pos_y": "120", "pin_position": "center"},
        headers=headers,
    ).get_json()
    c_right = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Right Pin", "pos_x": "120", "pos_y": "300", "pin_position": "right"},
        headers=headers,
    ).get_json()
    c_left = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Left Pin", "pos_x": "120", "pos_y": "480", "pin_position": "left"},
        headers=headers,
    ).get_json()
    anchor = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Anchor", "pos_x": "680", "pos_y": "260", "pin_position": "center"},
        headers=headers,
    ).get_json()
    client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Spacer note", "pos_x": 920, "pos_y": 120},
        headers=headers,
    )

    for card in (c_center, c_right, c_left):
        client.post(
            "/api/connections",
            json={"card_id_1": card["id"], "card_id_2": anchor["id"]},
            headers=headers,
        )

    def _yarn_start_x(page: Page, index: int) -> float:
        return page.evaluate(
            """idx => {
                const line = document.querySelectorAll('#connections-svg .yarn-line')[idx];
                const match = /^M\\s+([-0-9.]+)\\s+([-0-9.]+)/.exec(line.getAttribute('d'));
                return parseFloat(match[1]);
            }""",
            index,
        )

    seed = {"token": token, "board_id": board_id}
    page = _open_editor_page(browser, live_server, seed)
    try:
        _close_menu_if_open(page)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = 160;
                vp.viewport.panY = 80;
                vp.viewport.zoom = 1;
                vp.updateTransform();
            }"""
        )

        # 1. Center pin: resizing wider by +80px shifts pin x by +40px (checked during & after drag)
        center_sel = f".card[data-id='{c_center['id']}']"
        center_before = _read_item_geometry(page, center_sel)
        assert _yarn_start_x(page, 0) == pytest.approx(center_before["left"] + center_before["width"] / 2, abs=0.5)

        _drag_resize_handle(page, center_sel, "se", 80, 0, release=False)
        during_center = _read_item_geometry(page, center_sel)
        assert _yarn_start_x(page, 0) == pytest.approx(during_center["left"] + during_center["width"] / 2, abs=0.5)
        with page.expect_response(lambda r: f"/api/cards/{c_center['id']}" in r.url and r.request.method == "PUT"):
            page.mouse.up(button="left")
        assert _yarn_start_x(page, 0) == pytest.approx(
            center_before["left"] + (center_before["width"] + 80) / 2, abs=0.5
        )

        # 2. Right pin: resizing wider by +80px shifts pin x by +80px (pos_x + width - 32)
        right_sel = f".card[data-id='{c_right['id']}']"
        right_before = _read_item_geometry(page, right_sel)
        assert _yarn_start_x(page, 1) == pytest.approx(right_before["left"] + right_before["width"] - 32, abs=0.5)

        with page.expect_response(lambda r: f"/api/cards/{c_right['id']}" in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, right_sel, "se", 80, 0)
        assert _yarn_start_x(page, 1) == pytest.approx(
            right_before["left"] + right_before["width"] + 80 - 32, abs=0.5
        )

        # 3. Left pin: resizing SE keeps pin at pos_x + 32; resizing NW by -40px shifts pin x by -40px
        left_sel = f".card[data-id='{c_left['id']}']"
        left_before = _read_item_geometry(page, left_sel)
        assert _yarn_start_x(page, 2) == pytest.approx(left_before["left"] + 32, abs=0.5)

        with page.expect_response(lambda r: f"/api/cards/{c_left['id']}" in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, left_sel, "se", 80, 0)
        assert _yarn_start_x(page, 2) == pytest.approx(left_before["left"] + 32, abs=0.5)

        with page.expect_response(lambda r: f"/api/cards/{c_left['id']}" in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, left_sel, "nw", -40, 0)
        assert _yarn_start_x(page, 2) == pytest.approx(left_before["left"] - 40 + 32, abs=0.5)
    finally:
        page.context.close()


def test_resize_handle_double_click_resets_without_opening_editor(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    card_id = seed["cards"][0]["id"]
    note_id = seed["note"]["id"]
    page = _open_editor_page(browser, live_server, seed)
    try:
        _close_menu_if_open(page)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = 160;
                vp.viewport.panY = 80;
                vp.viewport.zoom = 1;
                vp.updateTransform();
            }"""
        )

        card_sel = f".card[data-id='{card_id}']"
        note_sel = f".note[data-id='{note_id}']"

        # Resize both card and note first
        with page.expect_response(lambda r: f"/api/cards/{card_id}" in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, card_sel, "se", 70, 50)
        with page.expect_response(lambda r: f"/api/notes/{note_id}" in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, note_sel, "se", 60, 40)

        assert _read_item_geometry(page, card_sel)["styleWidth"] != ""
        assert _read_item_geometry(page, note_sel)["styleWidth"] != ""

        # Double-click card resize handle -> resets dimensions, does NOT open #edit-panel
        with page.expect_response(lambda r: f"/api/cards/{card_id}" in r.url and r.request.method == "PUT"):
            page.locator(f"{card_sel} > .resize-handle.resize-se").dblclick()

        card_after = _read_item_geometry(page, card_sel)
        assert card_after["styleWidth"] == ""
        assert card_after["styleMinHeight"] == ""
        assert card_after["hasCustomHeight"] is False
        assert page.evaluate("document.getElementById('edit-panel').classList.contains('open')") is False

        # Double-click note resize handle -> resets dimensions, does NOT open .note-edit-area
        with page.expect_response(lambda r: f"/api/notes/{note_id}" in r.url and r.request.method == "PUT"):
            page.locator(f"{note_sel} > .resize-handle.resize-se").dblclick()

        note_after = _read_item_geometry(page, note_sel)
        assert note_after["styleWidth"] == ""
        assert note_after["styleMinHeight"] == ""
        assert note_after["hasCustomHeight"] is False
        assert page.locator(f"{note_sel} .note-edit-area").count() == 0
    finally:
        page.context.close()


def test_resize_persistence_across_reload(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    card_id = seed["cards"][0]["id"]
    note_id = seed["note"]["id"]
    card_sel = f".card[data-id='{card_id}']"
    note_sel = f".note[data-id='{note_id}']"

    page = _open_editor_page(browser, live_server, seed)
    try:
        _close_menu_if_open(page)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = 160;
                vp.viewport.panY = 80;
                vp.viewport.zoom = 1;
                vp.updateTransform();
            }"""
        )

        with page.expect_response(lambda r: f"/api/cards/{card_id}" in r.url and r.request.method == "PUT") as c_res:
            _drag_resize_handle(page, card_sel, "se", 90, 70)
        assert c_res.value.status == 200

        with page.expect_response(lambda r: f"/api/notes/{note_id}" in r.url and r.request.method == "PUT") as n_res:
            _drag_resize_handle(page, note_sel, "nw", -25, -20)
        assert n_res.value.status == 200

        saved_card = _read_item_geometry(page, card_sel)
        saved_note = _read_item_geometry(page, note_sel)
    finally:
        page.context.close()

    reloaded = _open_editor_page(browser, live_server, seed)
    try:
        reloaded_card = _read_item_geometry(reloaded, card_sel)
        reloaded_note = _read_item_geometry(reloaded, note_sel)

        assert reloaded_card["styleWidth"] == saved_card["styleWidth"]
        assert reloaded_card["styleMinHeight"] == saved_card["styleMinHeight"]
        assert reloaded_card["width"] == saved_card["width"]
        assert reloaded_card["height"] == saved_card["height"]
        assert reloaded_card["hasCustomHeight"] is True

        assert reloaded_note["styleWidth"] == saved_note["styleWidth"]
        assert reloaded_note["styleMinHeight"] == saved_note["styleMinHeight"]
        assert reloaded_note["left"] == pytest.approx(saved_note["left"], abs=0.5)
        assert reloaded_note["top"] == pytest.approx(saved_note["top"], abs=0.5)
        assert reloaded_note["hasCustomHeight"] is True
    finally:
        reloaded.context.close()


def test_shared_board_and_export_preserve_dimensions_without_handles(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    headers = auth_cookie_header(seed["token"])
    card_id = seed["cards"][0]["id"]
    note_id = seed["note"]["id"]

    assert (
        client.put(
            f"/api/cards/{card_id}",
            json={"width": 320, "height": 210},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/notes/{note_id}",
            json={"width": 240, "height": 190},
            headers=headers,
        ).status_code
        == 200
    )

    # 1. Shared board renders custom dimensions and zero .resize-handle elements
    shared_page = _open_shared_page(browser, live_server, seed)
    try:
        shared_info = shared_page.evaluate(
            """({ cardId, noteId }) => {
                const card = document.querySelector(`.card[data-id='${cardId}']`);
                const note = document.querySelector(`.note[data-id='${noteId}']`);
                return {
                    handleCount: document.querySelectorAll('.resize-handle').length,
                    cardWidth: card.style.width,
                    cardMinHeight: card.style.minHeight,
                    cardHasCustomHeight: card.classList.contains('has-custom-height'),
                    noteWidth: note.style.width,
                    noteMinHeight: note.style.minHeight,
                    noteHasCustomHeight: note.classList.contains('has-custom-height'),
                };
            }""",
            {"cardId": card_id, "noteId": note_id},
        )
        assert shared_info["handleCount"] == 0
        assert shared_info["cardWidth"] == "320px"
        assert shared_info["cardMinHeight"] == "210px"
        assert shared_info["cardHasCustomHeight"] is True
        assert shared_info["noteWidth"] == "240px"
        assert shared_info["noteMinHeight"] == "190px"
        assert shared_info["noteHasCustomHeight"] is True
    finally:
        shared_page.context.close()

    # 2. Export stage preserves custom dimensions and strips all .resize-handle / .resizing state
    editor_page = _open_editor_page(browser, live_server, seed)
    try:
        export_info = editor_page.evaluate(
            """async ({ cardId, noteId }) => {
                const { buildExportStage, computeExportBounds } = await import('/static/js/export.js');
                document.querySelector(`.card[data-id='${cardId}']`).classList.add('resizing');
                const stage = buildExportStage(computeExportBounds(), false, 1);
                const card = stage.querySelector(`.card[data-id='${cardId}']`);
                const note = stage.querySelector(`.note[data-id='${noteId}']`);
                return {
                    handleCount: stage.querySelectorAll('.resize-handle').length,
                    resizingCount: stage.querySelectorAll('.resizing').length,
                    cardWidth: card.style.width,
                    cardMinHeight: card.style.minHeight,
                    noteWidth: note.style.width,
                    noteMinHeight: note.style.minHeight,
                };
            }""",
            {"cardId": card_id, "noteId": note_id},
        )
        assert export_info["handleCount"] == 0
        assert export_info["resizingCount"] == 0
        assert export_info["cardWidth"] == "320px"
        assert export_info["cardMinHeight"] == "210px"
        assert export_info["noteWidth"] == "240px"
        assert export_info["noteMinHeight"] == "190px"
    finally:
        editor_page.context.close()


def test_minimal_card_resize_does_not_jump(
    browser: Browser, live_server: str, client: Any
) -> None:
    seed = _seed_board_data(client)
    headers = auth_cookie_header(seed["token"])
    resp = client.post(
        f"/api/boards/{seed['board_id']}/cards",
        json={"title": "Clue", "description": "", "pos_x": 300, "pos_y": 240},
        headers=headers,
    )
    assert resp.status_code == 201
    minimal_card_id = resp.get_json()["id"]

    page = _open_editor_page(browser, live_server, seed)
    try:
        _close_menu_if_open(page)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = 120;
                vp.viewport.panY = 80;
                vp.viewport.zoom = 1;
                vp.updateTransform();
            }"""
        )

        selector = f".card[data-id='{minimal_card_id}']"
        endpoint = f"/api/cards/{minimal_card_id}"
        before = _read_item_geometry(page, selector)
        assert before["height"] < 100

        # 1. Purely horizontal resize from SE must not cause a sudden vertical jump
        with page.expect_response(lambda r: endpoint in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, selector, "se", 30, 0)
        after_se = _read_item_geometry(page, selector)
        assert after_se["width"] == before["width"] + 30
        assert after_se["height"] == pytest.approx(before["height"], abs=2)

        # 2. Dragging NW downward past natural content height must keep the bottom edge anchored
        bottom_before_nw = after_se["top"] + after_se["height"]
        with page.expect_response(lambda r: endpoint in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, selector, "nw", -20, 30)
        after_nw = _read_item_geometry(page, selector)
        assert after_nw["top"] + after_nw["height"] == pytest.approx(bottom_before_nw, abs=1.5)
    finally:
        page.context.close()


def test_tall_image_card_resize_does_not_explode(
    browser: Browser, live_server: str, client: Any
) -> None:
    import io
    import struct
    import zlib

    def _make_png(width: int, height: int) -> bytes:
        raw = b"".join(b"\x00" + b"\x88\x44\x22" * width for _ in range(height))

        def _chunk(tag: bytes, data: bytes) -> bytes:
            return (
                struct.pack("!I", len(data))
                + tag
                + data
                + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            )

        ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw))
            + _chunk(b"IEND", b"")
        )

    seed = _seed_board_data(client)
    headers = auth_cookie_header(seed["token"])
    png_bytes = _make_png(80, 1000)
    resp = client.post(
        f"/api/boards/{seed['board_id']}/cards",
        data={
            "title": "Tall Photo",
            "description": "",
            "pos_x": "300",
            "pos_y": "200",
            "image": (io.BytesIO(png_bytes), "tall.png"),
        },
        content_type="multipart/form-data",
        headers=headers,
    )
    assert resp.status_code == 201
    tall_card_id = resp.get_json()["id"]

    page = _open_editor_page(browser, live_server, seed)
    try:
        _close_menu_if_open(page)
        page.evaluate(
            """async () => {
                const vp = await import('/static/js/viewport.js');
                vp.viewport.panX = 120;
                vp.viewport.panY = 80;
                vp.viewport.zoom = 1;
                vp.updateTransform();
            }"""
        )

        selector = f".card[data-id='{tall_card_id}']"
        endpoint = f"/api/cards/{tall_card_id}"
        page.wait_for_function(
            """sel => {
                const img = document.querySelector(`${sel} .card-image`);
                return img && img.complete && img.naturalHeight === 1000;
            }""",
            arg=selector,
            timeout=5000,
        )

        before = _read_item_geometry(page, selector)
        before_img_h = page.locator(f"{selector} .card-image").evaluate("el => el.offsetHeight")
        assert before_img_h == 180
        assert before["height"] < 300

        # 1. Purely horizontal resize must NOT explode card/image height to intrinsic 1000px
        with page.expect_response(lambda r: endpoint in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, selector, "se", 40, 0)
        after_w = _read_item_geometry(page, selector)
        after_w_img_h = page.locator(f"{selector} .card-image").evaluate("el => el.offsetHeight")
        assert after_w["width"] == before["width"] + 40
        assert after_w["height"] == pytest.approx(before["height"], abs=2)
        assert after_w_img_h == pytest.approx(before_img_h, abs=2)

        # 2. Stretching vertically by +80px expands both the card and image smoothly by ~80px
        with page.expect_response(lambda r: endpoint in r.url and r.request.method == "PUT"):
            _drag_resize_handle(page, selector, "se", 0, 80)
        after_h = _read_item_geometry(page, selector)
        after_h_img_h = page.locator(f"{selector} .card-image").evaluate("el => el.offsetHeight")
        assert after_h["height"] == pytest.approx(after_w["height"] + 80, abs=2)
        assert after_h_img_h == pytest.approx(after_w_img_h + 80, abs=3)
    finally:
        page.context.close()


def test_board_cork_pattern_moves_and_scales_with_viewport(
    browser: Browser, live_server: str, client: Any
) -> None:
    """The board cork background tiles cork-500.png and tracks pan and zoom in lockstep."""
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        result = page.evaluate(
            """async () => {
                const { viewport, updateTransform, CORK_TILE_SIZE } = await import('/static/js/viewport.js');
                const board = document.getElementById('board');
                viewport.panX = -145;
                viewport.panY = 230;
                viewport.zoom = 1.5;
                updateTransform();
                const cs = getComputedStyle(board);
                return {
                    tileSize: CORK_TILE_SIZE,
                    backgroundImage: cs.backgroundImage,
                    backgroundRepeat: cs.backgroundRepeat,
                    backgroundPosition: board.style.backgroundPosition,
                    backgroundSize: board.style.backgroundSize,
                };
            }"""
        )
        assert "cork-patterns/cork-500.png" in result["backgroundImage"]
        assert result["backgroundRepeat"] == "repeat"
        assert result["backgroundPosition"] == "-145px 230px"
        expected_tile = f"{int(result['tileSize'] * 1.5)}px {int(result['tileSize'] * 1.5)}px"
        assert result["backgroundSize"] == expected_tile
    finally:
        page.context.close()


def test_accessibility_dialogs_hit_targets_delete_guard_and_microcopy(
    browser: Browser, live_server: str, client: Any
) -> None:
    """Verify dialog ARIA attributes, hit target sizes, Delete key input guard, and English microcopy."""
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        # 1. All 10 modals + #edit-panel have role="dialog", aria-modal="true", and valid unique aria-labelledby
        dialog_ids = [
            "modal",
            "note-modal",
            "login-modal",
            "register-modal",
            "share-modal",
            "collaborators-modal",
            "export-modal",
            "feedback-modal",
            "help-modal",
            "confirm-modal",
            "edit-panel",
        ]
        dialog_info = page.evaluate(
            """ids => ids.map(id => {
                const el = document.getElementById(id);
                const labelledBy = el ? el.getAttribute('aria-labelledby') : null;
                const heading = labelledBy ? document.getElementById(labelledBy) : null;
                return {
                    id,
                    role: el ? el.getAttribute('role') : null,
                    ariaModal: el ? el.getAttribute('aria-modal') : null,
                    labelledBy,
                    headingExists: Boolean(heading && heading.textContent.trim()),
                };
            })""",
            dialog_ids,
        )
        seen_label_ids: set[str] = set()
        for info in dialog_info:
            assert info["role"] == "dialog", info
            assert info["ariaModal"] == "true", info
            assert info["labelledBy"], info
            assert info["headingExists"] is True, info
            assert info["labelledBy"] not in seen_label_ids, info
            seen_label_ids.add(info["labelledBy"])

        # 2. English color tooltips everywhere & 'Fit' instead of 'Reset Pan' in help modal
        expected_colors = ["White", "Manila", "Rose", "Green", "Dark"]
        microcopy = page.evaluate(
            """() => {
                const titles = sel => [...document.querySelectorAll(sel)].map(e => e.getAttribute('title'));
                return {
                    cardDotTitles: titles('.card .card-color-dot').slice(0, 5),
                    editDotTitles: titles('#edit-color-picker .color-dot'),
                    modalDotTitles: titles('#modal-color-picker .color-dot'),
                    helpText: document.getElementById('help-modal-body').textContent,
                };
            }"""
        )
        assert microcopy["cardDotTitles"] == expected_colors
        assert microcopy["editDotTitles"] == expected_colors
        assert microcopy["modalDotTitles"] == expected_colors
        assert "Reset Pan" not in microcopy["helpText"]
        assert "Fit" in microcopy["helpText"]

        # 3. Increased hit targets on .card-color-dot, sidebar buttons, and selection bar buttons
        dot_box = page.locator(".card .card-color-dot").first.bounding_box()
        assert dot_box is not None
        assert dot_box["width"] >= 20
        assert dot_box["height"] >= 20

        page.click("#menu-toggle")
        page.wait_for_selector("#menu.open")
        rename_box = page.locator(".board-rename-btn").first.bounding_box()
        delete_box = page.locator(".board-delete-btn").first.bounding_box()
        assert rename_box is not None and rename_box["width"] >= 28 and rename_box["height"] >= 28
        assert delete_box is not None and delete_box["width"] >= 28 and delete_box["height"] >= 28
        page.keyboard.press("Escape")

        # Select a card to reveal selection bar and verify button sizes
        card_selector = f".card[data-id='{seed['cards'][0]['id']}']"
        page.locator(card_selector).click()
        page.wait_for_selector("#selection-bar.visible")
        sel_btn_box = page.locator("#edit-selected-btn").bounding_box()
        deselect_box = page.locator("#deselect-btn").bounding_box()
        assert sel_btn_box is not None and sel_btn_box["height"] >= 28
        assert deselect_box is not None and deselect_box["width"] >= 28 and deselect_box["height"] >= 28

        # 4. Pressing Delete while focused in an input/textarea must NOT delete selected card
        page.click("#edit-selected-btn")
        page.wait_for_selector("#edit-panel.open")
        confirm_called = False

        def _on_dialog(dialog: Any) -> None:
            nonlocal confirm_called
            confirm_called = True
            dialog.dismiss()

        page.on("dialog", _on_dialog)
        page.focus("#edit-card-title")
        page.keyboard.press("Delete")
        page.focus("#edit-card-description")
        page.keyboard.press("Delete")
        assert confirm_called is False
        assert page.locator("#confirm-modal-overlay.open").count() == 0
        assert page.locator(card_selector).count() == 1
    finally:
        page.context.close()


def test_confirm_modal_and_unified_error_toasts(
    browser: Browser, live_server: str, client: Any
) -> None:
    """Verify in-app confirmation modal flows (Escape/Cancel/Backdrop/Confirm) and unified error toasts."""
    seed = _seed_board_data(client)
    page = _open_editor_page(browser, live_server, seed)
    try:
        native_dialog_seen = False

        def _on_dialog(dialog: Any) -> None:
            nonlocal native_dialog_seen
            native_dialog_seen = True
            dialog.dismiss()

        page.on("dialog", _on_dialog)

        card_id = seed["cards"][0]["id"]
        card_selector = f".card[data-id='{card_id}']"

        # Select card and trigger Delete -> opens in-app confirmation modal
        page.locator(card_selector).click()
        page.wait_for_selector("#selection-bar.visible")
        page.keyboard.press("Delete")
        page.wait_for_selector("#confirm-modal-overlay.open")

        assert page.locator("#confirm-modal-title").text_content() == "Delete Card"
        assert "Delete this card?" in (page.locator("#confirm-modal-message").text_content() or "")
        # Cancel button receives initial focus for danger confirmations
        page.wait_for_function(
            "() => document.activeElement && document.activeElement.id === 'confirm-modal-cancel-btn'"
        )

        # 1. Escape cancels without deleting
        page.keyboard.press("Escape")
        page.wait_for_function(
            "() => !document.getElementById('confirm-modal-overlay').classList.contains('open')"
        )
        assert page.locator(card_selector).count() == 1

        # 2. Backdrop click cancels without deleting
        page.keyboard.press("Delete")
        page.wait_for_selector("#confirm-modal-overlay.open")
        page.locator("#confirm-modal-overlay").click(position={"x": 5, "y": 5})
        page.wait_for_function(
            "() => !document.getElementById('confirm-modal-overlay').classList.contains('open')"
        )
        assert page.locator(card_selector).count() == 1

        # 3. Cancel button cancels without deleting
        page.keyboard.press("Delete")
        page.wait_for_selector("#confirm-modal-overlay.open")
        page.click("#confirm-modal-cancel-btn")
        page.wait_for_function(
            "() => !document.getElementById('confirm-modal-overlay').classList.contains('open')"
        )
        assert page.locator(card_selector).count() == 1

        # 4. Failed delete mutation surfaces an error toast in #toast-container
        def _fail_delete_once(route: Any) -> None:
            route.fulfill(
                status=500,
                content_type="application/json",
                body='{"error": "Simulated delete failure"}',
            )

        page.route(f"**/api/cards/{card_id}", _fail_delete_once)
        page.keyboard.press("Delete")
        page.wait_for_selector("#confirm-modal-overlay.open")
        page.click("#confirm-modal-confirm-btn")

        error_toast = page.locator("#toast-container .toast.toast-error").first
        error_toast.wait_for(state="visible", timeout=3000)
        assert "Simulated delete failure" in (error_toast.text_content() or "")
        assert error_toast.get_attribute("role") == "alert"
        assert page.locator(card_selector).count() == 1

        # Dismiss toast via close button
        error_toast.locator(".toast-close").click()
        page.wait_for_function(
            "() => document.querySelectorAll('#toast-container .toast').length === 0",
            timeout=3000,
        )

        # 5. Unroute and confirm deletion succeeds
        page.unroute(f"**/api/cards/{card_id}", _fail_delete_once)
        page.keyboard.press("Delete")
        page.wait_for_selector("#confirm-modal-overlay.open")
        with page.expect_response(
            lambda r: r.url.endswith(f"/api/cards/{card_id}") and r.request.method == "DELETE"
        ) as resp_del:
            page.click("#confirm-modal-confirm-btn")
        assert resp_del.value.status == 200
        page.wait_for_function(
            f"() => !document.querySelector(\".card[data-id='{card_id}']\")",
            timeout=3000,
        )

        assert native_dialog_seen is False
    finally:
        page.context.close()


def test_empty_board_onboarding_and_toolbar_sizing(
    browser: Browser, live_server: str, client: Any
) -> None:
    """Verify #empty-board-hint lifecycle (show/auto-hide/re-show) and dynamic #toolbar sizing."""
    reg_res = client.post(
        "/api/auth/register",
        json={"username": "detective_empty", "password": "password123"},
    )
    assert reg_res.status_code == 201, reg_res.get_json()
    token = extract_auth_cookie(reg_res)

    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.add_cookies(
        [
            {
                "name": AUTH_COOKIE_NAME,
                "value": token,
                "url": live_server,
                "httpOnly": True,
                "sameSite": "Lax",
            }
        ]
    )
    page = context.new_page()
    try:
        page.goto(f"{live_server}/board", wait_until="networkidle")

        # Before loading any board: #no-board-msg is visible, #empty-board-hint and #toolbar are hidden
        assert page.locator("#no-board-msg").is_visible() is True
        assert page.locator("#empty-board-hint").is_visible() is False
        assert page.locator("#toolbar").is_visible() is False

        # Create a brand-new empty board from the left menu
        page.click("#menu-toggle")
        page.fill("#new-board-name", "Fresh Case File")
        page.click("#create-board-btn")
        page.wait_for_selector("#empty-board-hint:not([hidden])", timeout=5000)

        assert page.locator("#no-board-msg").is_visible() is False
        assert page.locator("#empty-board-hint").is_visible() is True
        assert page.locator("#toolbar").is_visible() is True

        # Verify pointer-events allow board dblclick around hint while CTA buttons remain clickable
        pe = page.evaluate(
            """() => ({
                hint: getComputedStyle(document.getElementById('empty-board-hint')).pointerEvents,
                cardBtn: getComputedStyle(document.getElementById('empty-add-card-btn')).pointerEvents,
                noteBtn: getComputedStyle(document.getElementById('empty-add-note-btn')).pointerEvents,
            })"""
        )
        assert pe == {"hint": "none", "cardBtn": "auto", "noteBtn": "auto"}

        # Verify #toolbar fits all buttons without horizontal clipping on desktop and mobile viewports
        for vp in ({"width": 1280, "height": 800}, {"width": 375, "height": 667}):
            page.set_viewport_size(vp)
            metrics = page.evaluate(
                """() => {
                    const tb = document.getElementById('toolbar');
                    const tbRect = tb.getBoundingClientRect();
                    const btns = [...tb.querySelectorAll('.toolbar-btn')].map(b => {
                        const r = b.getBoundingClientRect();
                        return {
                            id: b.id,
                            left: r.left,
                            right: r.right,
                            scrollWidth: b.scrollWidth,
                            clientWidth: b.clientWidth,
                        };
                    });
                    return {
                        clientWidth: tb.clientWidth,
                        scrollWidth: tb.scrollWidth,
                        tbLeft: tbRect.left,
                        tbRight: tbRect.right,
                        vw: window.innerWidth,
                        btns,
                    };
                }"""
            )
            assert metrics["scrollWidth"] <= metrics["clientWidth"] + 1
            assert metrics["tbLeft"] >= 0
            assert metrics["tbRight"] <= metrics["vw"]
            assert len(metrics["btns"]) == 3
            for b in metrics["btns"]:
                assert b["left"] >= metrics["tbLeft"] - 1
                assert b["right"] <= metrics["tbRight"] + 1
                assert b["scrollWidth"] <= b["clientWidth"] + 1

        page.set_viewport_size({"width": 1280, "height": 800})
        page.keyboard.press("Escape")

        # Double-clicking on the corkboard around #empty-board-hint opens the card creation modal
        page.mouse.dblclick(900, 300)
        page.wait_for_selector("#modal-overlay.open", timeout=3000)
        page.keyboard.press("Escape")
        page.wait_for_function(
            "() => !document.getElementById('modal-overlay').classList.contains('open')",
            timeout=3000,
        )

        # Clicking the quick CTA (+ Add First Card) creates a card and auto-hides #empty-board-hint
        page.click("#empty-add-card-btn")
        page.wait_for_selector("#modal-overlay.open", timeout=3000)
        page.fill("#card-title", "First Clue")
        with page.expect_response(
            lambda r: r.url.endswith("/cards") and r.request.method == "POST"
        ) as resp_create:
            page.click("#card-submit-btn")
        assert resp_create.value.status == 201
        page.wait_for_selector(".card", timeout=3000)
        assert page.locator("#empty-board-hint").is_visible() is False

        # Deleting the only card re-shows #empty-board-hint
        page.locator(".card").first.click()
        page.wait_for_selector("#selection-bar.visible", timeout=3000)
        page.keyboard.press("Delete")
        page.wait_for_selector("#confirm-modal-overlay.open", timeout=3000)
        page.click("#confirm-modal-confirm-btn")
        page.wait_for_function("() => document.querySelectorAll('.card').length === 0", timeout=3000)
        assert page.locator("#empty-board-hint").is_visible() is True
    finally:
        context.close()


def test_collaborators_modal_preserves_spaces_and_auth_validation(
    live_server: str, browser: Browser, client: Any
) -> None:
    """Playwright UI test for GH #14: spaced usernames in Collaborate modal & auth validation."""
    from werkzeug.security import generate_password_hash

    from detectiveboard.database import db_session
    from detectiveboard.services import accounts

    seeded = _seed_board_data(client)

    # Seed pre-existing legacy accounts whose usernames contain spaces.
    with db_session() as session:
        for legacy_name in ("roni iron", "jane doe", "alpha one", "beta two", "gamma three"):
            accounts.create_user(
                session, legacy_name, generate_password_hash("password123")
            )
        session.commit()

    page = _open_editor_page(browser, live_server, seeded)
    try:
        # Open Collaborate modal
        page.click("#collaborate-btn")
        page.wait_for_selector("#collaborators-modal-overlay.open", timeout=5000)

        input_loc = page.locator("#collaborators-username-input")
        chips_loc = page.locator("#collaborators-chips .collaborator-chip")
        read_chips_js = (
            "() => [...document.querySelectorAll('#collaborators-chips .collaborator-chip')]"
            ".map(c => c.firstChild.textContent)"
        )

        # 1. Typing a username with spaces + Enter creates a single chip and invites successfully
        input_loc.fill("roni iron")
        input_loc.press("Enter")
        assert chips_loc.count() == 1
        assert page.evaluate(read_chips_js) == ["roni iron"]

        with page.expect_response(
            lambda r: "/collaborators" in r.url and r.request.method == "POST"
        ) as resp_invite:
            page.click("#collaborators-add-btn")
        assert resp_invite.value.status == 201
        page.wait_for_selector("#collaborators-form-success:not([hidden])", timeout=5000)
        assert "roni iron" in (page.locator("#collaborators-form-success").text_content() or "")
        assert "roni iron" in (page.locator("#collaborators-list").text_content() or "")

        # 2. Pasting a single username with spaces does NOT split on spaces
        page.evaluate(
            """() => {
                const input = document.getElementById('collaborators-username-input');
                input.focus();
                const dt = new DataTransfer();
                dt.setData('text/plain', 'jane doe');
                const evt = new ClipboardEvent('paste', {
                    clipboardData: dt,
                    bubbles: true,
                    cancelable: true,
                });
                const notPrevented = input.dispatchEvent(evt);
                if (notPrevented) {
                    input.value = 'jane doe';
                }
            }"""
        )
        assert chips_loc.count() == 0
        assert input_loc.input_value() == "jane doe"
        input_loc.press("Enter")
        assert chips_loc.count() == 1
        assert page.evaluate(read_chips_js) == ["jane doe"]

        with page.expect_response(
            lambda r: "/collaborators" in r.url and r.request.method == "POST"
        ) as resp_paste_single:
            page.click("#collaborators-add-btn")
        assert resp_paste_single.value.status == 201
        page.wait_for_selector("#collaborators-form-success:not([hidden])", timeout=5000)
        assert "jane doe" in (page.locator("#collaborators-list").text_content() or "")

        # 3. Pasting comma- and newline-separated lists still splits into multiple chips
        #    while preserving internal spaces inside each username
        page.evaluate(
            """() => {
                const input = document.getElementById('collaborators-username-input');
                input.focus();
                const dt = new DataTransfer();
                dt.setData('text/plain', 'alpha one, beta two\\ngamma three');
                const evt = new ClipboardEvent('paste', {
                    clipboardData: dt,
                    bubbles: true,
                    cancelable: true,
                });
                input.dispatchEvent(evt);
            }"""
        )
        assert page.evaluate(read_chips_js) == ["alpha one", "beta two", "gamma three"]

        with page.expect_response(
            lambda r: "/collaborators" in r.url and r.request.method == "POST"
        ) as resp_multi:
            page.click("#collaborators-add-btn")
        assert resp_multi.value.status == 201
        page.wait_for_selector("#collaborators-form-success:not([hidden])", timeout=5000)
        list_text = page.locator("#collaborators-list").text_content() or ""
        for name in ("roni iron", "jane doe", "alpha one", "beta two", "gamma three"):
            assert name in list_text
    finally:
        page.context.close()

    # 4. Logged-out browser context: register rejects spaces/commas; login works for legacy spaced username
    anon_ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    anon_page = anon_ctx.new_page()
    try:
        anon_page.goto(f"{live_server}/board", wait_until="networkidle")
        anon_page.click('[data-action="open-register-modal"]')
        anon_page.wait_for_selector("#register-modal-overlay.open", timeout=5000)

        anon_page.fill("#register-username", "bad user")
        anon_page.fill("#register-password", "password123")
        with anon_page.expect_response(
            lambda r: r.url.endswith("/api/auth/register") and r.request.method == "POST"
        ) as reg_space:
            anon_page.click("#register-form button[type='submit']")
        assert reg_space.value.status == 400
        assert (
            anon_page.locator("#register-error").text_content()
            == "Username cannot contain spaces"
        )

        anon_page.fill("#register-username", "bad,user")
        with anon_page.expect_response(
            lambda r: r.url.endswith("/api/auth/register") and r.request.method == "POST"
        ) as reg_comma:
            anon_page.click("#register-form button[type='submit']")
        assert reg_comma.value.status == 400
        assert (
            anon_page.locator("#register-error").text_content()
            == "Username cannot contain commas"
        )

        # Close register modal and log in as legacy spaced username 'roni iron'
        anon_page.click("#register-modal-overlay .modal-close")
        anon_page.click('[data-action="open-login-modal"]')
        anon_page.wait_for_selector("#login-modal-overlay.open", timeout=5000)
        anon_page.fill("#login-username", "roni iron")
        anon_page.fill("#login-password", "password123")
        with anon_page.expect_response(
            lambda r: r.url.endswith("/api/auth/login") and r.request.method == "POST"
        ) as login_resp:
            anon_page.click("#login-form button[type='submit']")
        assert login_resp.value.status == 200
        anon_page.wait_for_selector("#auth-logged-in:not([hidden])", timeout=5000)
        assert anon_page.locator("#auth-username").text_content() == "roni iron"
    finally:
        anon_ctx.close()
