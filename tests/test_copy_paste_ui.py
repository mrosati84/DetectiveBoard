"""Headless Chromium UI tests for Ctrl+C / Ctrl+V copy-paste on DetectiveBoard."""

from __future__ import annotations

import io
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright
from werkzeug.serving import make_server

from app import app
from detectiveboard.config import AUTH_COOKIE_NAME
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

VALID_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _seed_boards(client: Any) -> dict[str, Any]:
    reg_res = client.post(
        "/api/auth/register",
        json={"username": "detective_cp", "password": "password123"},
    )
    assert reg_res.status_code == 201, reg_res.get_json()
    token = extract_auth_cookie(reg_res)
    headers = auth_cookie_header(token)

    board_a = client.post(
        "/api/boards", json={"name": "Board A"}, headers=headers
    ).get_json()["id"]
    board_b = client.post(
        "/api/boards", json={"name": "Board B"}, headers=headers
    ).get_json()["id"]

    card_1 = client.post(
        f"/api/boards/{board_a}/cards",
        data={
            "title": "Image Clue",
            "description": "Photo clue",
            "pos_x": "100",
            "pos_y": "120",
            "image": (io.BytesIO(VALID_PNG), "clue.png"),
        },
        content_type="multipart/form-data",
        headers=headers,
    ).get_json()

    card_2 = client.post(
        f"/api/boards/{board_a}/cards",
        json={"title": "Connected Clue", "pos_x": 380, "pos_y": 120},
        headers=headers,
    ).get_json()

    card_unselected = client.post(
        f"/api/boards/{board_a}/cards",
        json={"title": "Outside Card", "pos_x": 700, "pos_y": 120},
        headers=headers,
    ).get_json()

    # Internal connection between card_1 and card_2; external connection to unselected card.
    assert (
        client.post(
            "/api/connections",
            json={"card_id_1": card_1["id"], "card_id_2": card_2["id"]},
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/connections",
            json={"card_id_1": card_2["id"], "card_id_2": card_unselected["id"]},
            headers=headers,
        ).status_code
        == 201
    )

    note = client.post(
        f"/api/boards/{board_a}/notes",
        json={"content": "Remember this note", "pos_x": 120, "pos_y": 320},
        headers=headers,
    ).get_json()

    symbol = client.post(
        f"/api/boards/{board_a}/symbols",
        json={"symbol_type": "circle", "color": "#d9412e", "pos_x": 380, "pos_y": 300},
        headers=headers,
    ).get_json()

    return {
        "token": token,
        "board_a": board_a,
        "board_b": board_b,
        "card_1": card_1,
        "card_2": card_2,
        "card_unselected": card_unselected,
        "note": note,
        "symbol": symbol,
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


@pytest.fixture
def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    custom_uploads = tmp_path / "ui_cp_uploads"
    custom_uploads.mkdir()
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(custom_uploads))
    return custom_uploads


def _open_board_by_name(browser: Browser, base_url: str, token: str, board_name: str) -> Page:
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.add_cookies(
        [
            {
                "name": AUTH_COOKIE_NAME,
                "value": token,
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
    page.locator(".board-item-name", has_text=board_name).click()
    page.wait_for_selector("#toolbar:not([hidden])")
    return page


def _select_items_by_id(
    page: Page,
    card_ids: list[int],
    note_ids: list[int],
    symbol_ids: list[int],
) -> None:
    page.evaluate(
        """async ({ cardIds, noteIds, symbolIds }) => {
            const { applySelectionSets } = await import('/static/js/board/selection.js');
            applySelectionSets(new Set(cardIds), new Set(noteIds), new Set(symbolIds));
        }""",
        {"cardIds": card_ids, "noteIds": note_ids, "symbolIds": symbol_ids},
    )


def _dispatch_paste_image(page: Page) -> None:
    page.evaluate(
        """async () => {
            const c = document.createElement('canvas');
            c.width = 40;
            c.height = 40;
            const ctx = c.getContext('2d');
            ctx.fillStyle = '#c84b31';
            ctx.fillRect(0, 0, 40, 40);
            const blob = await new Promise(res => c.toBlob(res, 'image/png'));
            const file = new File([blob], 'screenshot.png', { type: 'image/png' });
            const dt = new DataTransfer();
            dt.items.add(file);
            const evt = new ClipboardEvent('paste', {
                clipboardData: dt,
                bubbles: true,
                cancelable: true,
            });
            document.dispatchEvent(evt);
        }"""
    )


def test_copy_paste_multi_selection_offset_connections_and_image_independence(
    browser: Browser, live_server: str, client: Any, upload_dir: Path
) -> None:
    seed = _seed_boards(client)
    page = _open_board_by_name(browser, live_server, seed["token"], "Board A")
    page_errors: list[str] = []
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    try:
        page.wait_for_selector(f'.card[data-id="{seed["card_1"]["id"]}"]')
        _select_items_by_id(
            page,
            [seed["card_1"]["id"], seed["card_2"]["id"]],
            [seed["note"]["id"]],
            [seed["symbol"]["id"]],
        )

        page.keyboard.press("Control+c")
        toast_text = page.locator("#toast-container .toast-message").last.text_content()
        assert toast_text is not None and "Copied 4 items" in toast_text

        # First paste: +24px offset, internal connection preserved, external excluded, auto-selected.
        page.keyboard.press("Control+v")
        expect(page.locator(".card")).to_have_count(5)
        expect(page.locator(".note")).to_have_count(2)
        expect(page.locator(".symbol")).to_have_count(2)
        expect(page.locator("#connections-svg .yarn-group")).to_have_count(3)

        first_paste = page.evaluate(
            """({ origCard1Id, origCard2Id, origNoteId, origSymId }) => {
                const selectedCards = [...document.querySelectorAll('.card.selected')];
                const selectedNotes = [...document.querySelectorAll('.note.selected')];
                const selectedSymbols = [...document.querySelectorAll('.symbol.selected')];
                const orig1 = document.querySelector(`.card[data-id="${origCard1Id}"]`);
                const orig2 = document.querySelector(`.card[data-id="${origCard2Id}"]`);
                const origN = document.querySelector(`.note[data-id="${origNoteId}"]`);
                const origS = document.querySelector(`.symbol[data-id="${origSymId}"]`);
                const copyImgCard = selectedCards.find(el => el.querySelector('.card-image'));
                const copyImg = copyImgCard ? copyImgCard.querySelector('.card-image') : null;
                const origImg = orig1.querySelector('.card-image');
                return {
                    selectedCardCount: selectedCards.length,
                    selectedNoteCount: selectedNotes.length,
                    selectedSymCount: selectedSymbols.length,
                    orig1Selected: orig1.classList.contains('selected'),
                    dx1: parseFloat(copyImgCard.style.left) - parseFloat(orig1.style.left),
                    dy1: parseFloat(copyImgCard.style.top) - parseFloat(orig1.style.top),
                    origNotePos: { x: parseFloat(origN.style.left), y: parseFloat(origN.style.top) },
                    copyNotePos: {
                        x: parseFloat(selectedNotes[0].style.left),
                        y: parseFloat(selectedNotes[0].style.top),
                    },
                    origSymPos: { x: parseFloat(origS.style.left), y: parseFloat(origS.style.top) },
                    copySymPos: {
                        x: parseFloat(selectedSymbols[0].style.left),
                        y: parseFloat(selectedSymbols[0].style.top),
                    },
                    copyImgSrc: copyImg ? copyImg.getAttribute('src') : null,
                    origImgSrc: origImg ? origImg.getAttribute('src') : null,
                    copyCardId: copyImgCard ? Number(copyImgCard.dataset.id) : null,
                    orig2Z: Number(orig2.dataset.zIndex),
                    copyNoteZ: Number(selectedNotes[0].dataset.zIndex),
                    copySymZ: Number(selectedSymbols[0].dataset.zIndex),
                    copyCardZ: Number(copyImgCard.dataset.zIndex),
                };
            }""",
            {
                "origCard1Id": seed["card_1"]["id"],
                "origCard2Id": seed["card_2"]["id"],
                "origNoteId": seed["note"]["id"],
                "origSymId": seed["symbol"]["id"],
            },
        )
        assert first_paste["selectedCardCount"] == 2
        assert first_paste["selectedNoteCount"] == 1
        assert first_paste["selectedSymCount"] == 1
        assert first_paste["orig1Selected"] is False
        assert first_paste["dx1"] == 24
        assert first_paste["dy1"] == 24
        assert first_paste["copyNotePos"]["x"] - first_paste["origNotePos"]["x"] == 24
        assert first_paste["copyNotePos"]["y"] - first_paste["origNotePos"]["y"] == 24
        assert first_paste["copySymPos"]["x"] - first_paste["origSymPos"]["x"] == 24
        assert first_paste["copySymPos"]["y"] - first_paste["origSymPos"]["y"] == 24
        assert first_paste["copyImgSrc"] is not None
        assert first_paste["copyImgSrc"] != first_paste["origImgSrc"]
        assert first_paste["copyCardZ"] < first_paste["copyNoteZ"] < first_paste["copySymZ"]

        # Second paste cascades to +48px from original.
        page.keyboard.press("Control+v")
        expect(page.locator(".card")).to_have_count(7)
        second_offset = page.evaluate(
            """({ origNoteId }) => {
                const origN = document.querySelector(`.note[data-id="${origNoteId}"]`);
                const selectedNote = document.querySelector('.note.selected');
                return {
                    dx: parseFloat(selectedNote.style.left) - parseFloat(origN.style.left),
                    dy: parseFloat(selectedNote.style.top) - parseFloat(origN.style.top),
                };
            }""",
            {"origNoteId": seed["note"]["id"]},
        )
        assert second_offset["dx"] == 48
        assert second_offset["dy"] == 48

        # Deleting the original image card leaves the copied card's image intact and loaded.
        headers = auth_cookie_header(seed["token"])
        assert (
            client.delete(
                f"/api/cards/{seed['card_1']['id']}", headers=headers
            ).status_code
            == 200
        )
        copy_img_resp = client.get(first_paste["copyImgSrc"])
        assert copy_img_resp.status_code == 200
        page.reload(wait_until="networkidle")
        page.click("#menu-toggle")
        page.locator(".board-item-name", has_text="Board A").click()
        page.wait_for_selector(f'.card[data-id="{first_paste["copyCardId"]}"] .card-image')
        nat_w = page.evaluate(
            """(cardId) => {
                const img = document.querySelector(`.card[data-id="${cardId}"] .card-image`);
                return img ? img.naturalWidth : 0;
            }""",
            first_paste["copyCardId"],
        )
        assert nat_w > 0
        assert page_errors == []
    finally:
        page.context.close()


def test_cross_board_paste_positions_in_visible_viewport(
    browser: Browser, live_server: str, client: Any, upload_dir: Path
) -> None:
    seed = _seed_boards(client)
    page = _open_board_by_name(browser, live_server, seed["token"], "Board A")
    try:
        page.wait_for_selector(f'.card[data-id="{seed["card_1"]["id"]}"]')
        _select_items_by_id(
            page,
            [seed["card_1"]["id"]],
            [seed["note"]["id"]],
            [seed["symbol"]["id"]],
        )
        page.keyboard.press("Control+c")

        # Switch to Board B (empty board) and paste.
        page.click("#menu-toggle")
        page.locator(".board-item-name", has_text="Board B").click()
        expect(page.locator(".card")).to_have_count(0)

        page.keyboard.press("Control+v")
        expect(page.locator(".card")).to_have_count(1)
        expect(page.locator(".note")).to_have_count(1)
        expect(page.locator(".symbol")).to_have_count(1)

        # Verify pasted items are inside the visible viewport.
        in_view = page.evaluate(
            """() => {
                const boardRect = document.getElementById('board').getBoundingClientRect();
                const items = [...document.querySelectorAll('.card, .note, .symbol')];
                return items.every(el => {
                    const r = el.getBoundingClientRect();
                    return r.right > boardRect.left && r.left < boardRect.right &&
                           r.bottom > boardRect.top && r.top < boardRect.bottom;
                });
            }"""
        )
        assert in_view is True
    finally:
        page.context.close()


def test_copy_paste_does_not_interfere_with_note_editing_or_image_paste(
    browser: Browser, live_server: str, client: Any, upload_dir: Path
) -> None:
    seed = _seed_boards(client)
    page = _open_board_by_name(browser, live_server, seed["token"], "Board A")
    try:
        page.wait_for_selector(f'.note[data-id="{seed["note"]["id"]}"]')
        # Put items into internal clipboard first.
        _select_items_by_id(page, [seed["card_2"]["id"]], [], [])
        page.keyboard.press("Control+c")

        # 1. Inline note editing uses native Ctrl+C / Ctrl+V without duplicating board items.
        note_el = page.locator(f'.note[data-id="{seed["note"]["id"]}"]')
        note_el.dblclick()
        textarea = note_el.locator("textarea.note-edit-area")
        textarea.wait_for(state="visible")
        textarea.fill("Hello")
        textarea.select_text()
        page.keyboard.press("Control+c")
        page.keyboard.press("End")
        page.keyboard.press("Control+v")
        assert textarea.input_value() == "HelloHello"
        assert page.locator(".card").count() == 3

        # Exit note edit mode.
        page.keyboard.press("Escape")
        textarea.wait_for(state="detached")

        # 2. Image paste from system clipboard takes precedence over internal clipboard.
        _dispatch_paste_image(page)
        page.wait_for_selector("#image-import-modal-overlay.open")
        assert page.locator(".card").count() == 3

        # Close image import modal and confirm help modal lists Ctrl+C / Ctrl+V.
        page.keyboard.press("Escape")
        page.locator("#help-btn").click()
        page.wait_for_selector("#help-modal-overlay.open")
        help_text = page.locator("#help-modal-body").text_content() or ""
        assert "Ctrl + C" in help_text
        assert "Ctrl + V" in help_text
    finally:
        page.context.close()


def test_middle_mouse_button_pan_and_click_never_triggers_paste(
    browser: Browser, live_server: str, client: Any, upload_dir: Path
) -> None:
    seed = _seed_boards(client)
    page = _open_board_by_name(browser, live_server, seed["token"], "Board A")
    try:
        page.wait_for_selector(f'.card[data-id="{seed["card_2"]["id"]}"]')
        _select_items_by_id(page, [seed["card_2"]["id"]], [], [])
        page.keyboard.press("Control+c")
        expect(page.locator(".card")).to_have_count(3)

        # MMB click on board must not trigger paste (even if Linux fires paste right after).
        page.mouse.click(640, 400, button="middle")
        page.evaluate(
            """() => {
                const evt = new ClipboardEvent('paste', {
                    clipboardData: new DataTransfer(),
                    bubbles: true,
                    cancelable: true,
                });
                document.dispatchEvent(evt);
            }"""
        )
        page.wait_for_timeout(150)
        expect(page.locator(".card")).to_have_count(3)

        # MMB drag-pan on board must not trigger paste either.
        page.mouse.move(640, 400)
        page.mouse.down(button="middle")
        page.mouse.move(760, 460)
        page.mouse.up(button="middle")
        page.evaluate(
            """() => {
                const evt = new ClipboardEvent('paste', {
                    clipboardData: new DataTransfer(),
                    bubbles: true,
                    cancelable: true,
                });
                document.dispatchEvent(evt);
            }"""
        )
        page.wait_for_timeout(150)
        expect(page.locator(".card")).to_have_count(3)

        # Explicit Ctrl+V immediately after MMB pan still pastes normally.
        page.keyboard.press("Control+v")
        expect(page.locator(".card")).to_have_count(4)
    finally:
        page.context.close()
