"""Headless Chromium UI tests for clipboard image paste, drag & drop, and photo cards."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, sync_playwright
from werkzeug.serving import make_server

from app import app
from detectiveboard.config import AUTH_COOKIE_NAME
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _seed_board(client: Any) -> dict[str, Any]:
    reg_res = client.post(
        "/api/auth/register",
        json={"username": "detective_img", "password": "password123"},
    )
    assert reg_res.status_code == 201, reg_res.get_json()
    token = extract_auth_cookie(reg_res)
    headers = auth_cookie_header(token)

    board_res = client.post(
        "/api/boards",
        json={"name": "Photo Intake Case"},
        headers=headers,
    )
    assert board_res.status_code == 201
    board_id = board_res.get_json()["id"]

    card = client.post(
        f"/api/boards/{board_id}/cards",
        json={
            "title": "Existing Suspect",
            "description": "Keep me intact",
            "color": "#f5e6c8",
            "pos_x": 180,
            "pos_y": 160,
        },
        headers=headers,
    ).get_json()

    share_res = client.post(f"/api/boards/{board_id}/share", headers=headers)
    assert share_res.status_code in (200, 201)
    share_token = share_res.get_json()["share_token"]

    return {
        "token": token,
        "board_id": board_id,
        "card": card,
        "share_token": share_token,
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
    custom_uploads = tmp_path / "ui_uploads"
    custom_uploads.mkdir()
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(custom_uploads))
    return custom_uploads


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
    return page


def _dispatch_paste_image(
    page: Page,
    *,
    width: int = 400,
    height: int = 200,
    mime: str = "image/png",
    name: str = "screenshot.png",
    noisy: bool = False,
) -> None:
    page.evaluate(
        """async ({ width, height, mime, name, noisy }) => {
            const c = document.createElement('canvas');
            c.width = width;
            c.height = height;
            const ctx = c.getContext('2d');
            if (noisy) {
                const imgData = ctx.createImageData(width, height);
                const d = imgData.data;
                let seed = 42;
                for (let i = 0; i < d.length; i += 4) {
                    seed = (seed * 1664525 + 1013904223) >>> 0;
                    d[i] = seed & 255;
                    d[i + 1] = (seed >>> 8) & 255;
                    d[i + 2] = (seed >>> 16) & 255;
                    d[i + 3] = 255;
                }
                ctx.putImageData(imgData, 0, 0);
            } else {
                ctx.fillStyle = '#c84b31';
                ctx.fillRect(0, 0, width, height);
                ctx.fillStyle = '#f5e6c8';
                ctx.fillRect(20, 20, width - 40, height - 40);
            }
            const blob = await new Promise(res => c.toBlob(res, mime));
            const file = new File([blob], name, { type: mime });
            const dt = new DataTransfer();
            dt.items.add(file);
            const evt = new ClipboardEvent('paste', {
                clipboardData: dt,
                bubbles: true,
                cancelable: true,
            });
            document.dispatchEvent(evt);
        }""",
        {"width": width, "height": height, "mime": mime, "name": name, "noisy": noisy},
    )


def _dispatch_drop_images(
    page: Page,
    *,
    target_selector: str = "#board",
    files: list[dict[str, Any]],
    client_x: float = 640,
    client_y: float = 360,
) -> None:
    page.evaluate(
        """async ({ targetSelector, files, clientX, clientY }) => {
            const target = document.querySelector(targetSelector);
            const dt = new DataTransfer();
            for (const f of files) {
                const c = document.createElement('canvas');
                c.width = f.width || 240;
                c.height = f.height || 180;
                const ctx = c.getContext('2d');
                ctx.fillStyle = f.color || '#2e8b57';
                ctx.fillRect(0, 0, c.width, c.height);
                const mime = f.mime || 'image/png';
                const blob = await new Promise(res => c.toBlob(res, mime));
                dt.items.add(new File([blob], f.name, { type: mime }));
            }
            const opts = { bubbles: true, cancelable: true, clientX, clientY, dataTransfer: dt };
            target.dispatchEvent(new DragEvent('dragenter', opts));
            target.dispatchEvent(new DragEvent('dragover', opts));
            target.dispatchEvent(new DragEvent('drop', opts));
        }""",
        {
            "targetSelector": target_selector,
            "files": files,
            "clientX": client_x,
            "clientY": client_y,
        },
    )


def test_paste_creates_image_only_card_and_promotes_to_full_card(
    client: Any, live_server: str, browser: Browser, upload_dir: Path
) -> None:
    seed = _seed_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        _dispatch_paste_image(page, width=400, height=200, mime="image/png", name="clip.png")
        page.wait_for_selector("#image-import-modal-overlay.open")
        assert page.locator("#image-import-add-photos-btn").is_visible()
        assert page.locator("#image-import-full-card-btn").is_visible()

        # Enter confirms the primary "Add as Photo" action
        page.keyboard.press("Enter")
        page.wait_for_selector(".card.card-image-only")

        photo = page.locator(".card.card-image-only")
        assert photo.locator(".card-title").count() == 0
        assert photo.locator(".card-image").count() == 1
        box = photo.bounding_box()
        assert box is not None
        assert box["width"] > box["height"]  # landscape ratio preserved

        # Double-click promotes photo card to standard titled card
        photo.dblclick()
        page.wait_for_selector("#edit-panel.open")
        assert page.locator("#edit-card-title-required").is_hidden()
        page.fill("#edit-card-title", "Promoted Evidence")
        page.click("#edit-card-submit-btn")
        page.wait_for_selector("#edit-panel.open", state="detached")
        assert page.locator(".card.card-image-only").count() == 0
        assert page.locator(".card-title", has_text="Promoted Evidence").is_visible()
    finally:
        page.context.close()


def test_paste_create_full_card_and_paste_inside_create_modal(
    client: Any, live_server: str, browser: Browser, upload_dir: Path
) -> None:
    seed = _seed_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        _dispatch_paste_image(page, width=200, height=200, mime="image/png", name="full.png")
        page.wait_for_selector("#image-import-modal-overlay.open")
        page.click("#image-import-full-card-btn")
        page.wait_for_selector("#modal-overlay.open")
        assert page.locator("#card-image-preview").is_visible()
        assert page.locator("#card-title-required").is_hidden()
        page.fill("#card-title", "From Paste Modal")
        page.click("#card-submit-btn")
        page.wait_for_selector("#modal-overlay.open", state="detached")
        assert page.locator(".card-title", has_text="From Paste Modal").is_visible()

        # Pasting while New Card modal is open stages directly into the dropzone
        page.click("#add-card-btn")
        page.wait_for_selector("#modal-overlay.open")
        _dispatch_paste_image(page, width=200, height=150, mime="image/png", name="inmodal.png")
        page.wait_for_selector("#card-image-preview:not([hidden])")
        assert page.locator("#image-import-modal-overlay.open").count() == 0
    finally:
        page.context.close()


def test_paste_with_selected_card_offers_attach_preserving_title(
    client: Any, live_server: str, browser: Browser, upload_dir: Path
) -> None:
    seed = _seed_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        existing_id = seed["card"]["id"]
        card_el = page.locator(f'.card[data-id="{existing_id}"]')
        card_el.click()
        page.wait_for_selector(f'.card[data-id="{existing_id}"].selected')

        _dispatch_paste_image(page, width=240, height=180, mime="image/png", name="attach.png")
        page.wait_for_selector("#image-import-modal-overlay.open")
        attach_btn = page.locator("#image-import-attach-btn")
        assert attach_btn.is_visible()
        assert "Existing Suspect" in attach_btn.inner_text()

        # Primary is still Add as Photo for safety
        assert "btn-primary" in (
            page.locator("#image-import-add-photos-btn").get_attribute("class") or ""
        )

        attach_btn.click()
        page.wait_for_selector("#image-import-modal-overlay.open", state="detached")
        assert card_el.locator(".card-image").count() == 1
        assert card_el.locator(".card-title").inner_text() == "Existing Suspect"
    finally:
        page.context.close()


def test_drop_single_onto_board_onto_card_and_multi_drop(
    client: Any, live_server: str, browser: Browser, upload_dir: Path
) -> None:
    seed = _seed_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        existing_id = seed["card"]["id"]
        card_sel = f'.card[data-id="{existing_id}"]'

        # Single drop onto existing card -> attach is primary
        _dispatch_drop_images(
            page,
            target_selector=card_sel,
            files=[{"name": "dropped_on_card.png", "width": 200, "height": 200}],
        )
        page.wait_for_selector("#image-import-modal-overlay.open")
        assert "btn-primary" in (
            page.locator("#image-import-attach-btn").get_attribute("class") or ""
        )
        page.keyboard.press("Enter")
        page.wait_for_selector("#image-import-modal-overlay.open", state="detached")
        assert page.locator(f"{card_sel} .card-image").count() == 1

        # Multi-file drop (3 images) -> creates 3 photo cards, no Create Full Card button
        _dispatch_drop_images(
            page,
            target_selector="#board",
            files=[
                {"name": "m1.png", "width": 220, "height": 160, "color": "#2e8b57"},
                {"name": "m2.png", "width": 220, "height": 220, "color": "#c84b31"},
                {"name": "m3.png", "width": 160, "height": 220, "color": "#3b5998"},
            ],
            client_x=700,
            client_y=360,
        )
        page.wait_for_selector("#image-import-modal-overlay.open")
        assert "3" in page.locator("#image-import-modal-title").inner_text()
        assert page.locator("#image-import-full-card-btn").count() == 0
        page.click("#image-import-add-photos-btn")
        page.wait_for_function(
            "() => document.querySelectorAll('.card.card-image-only').length === 3"
        )
    finally:
        page.context.close()


def test_oversized_and_webp_images_optimized_and_shared_view_clean(
    client: Any, live_server: str, browser: Browser, upload_dir: Path
) -> None:
    seed = _seed_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        # WebP input gets optimized/converted cleanly to PNG/JPEG
        _dispatch_paste_image(
            page, width=320, height=200, mime="image/webp", name="clip.webp"
        )
        page.wait_for_selector("#image-import-modal-overlay.open")
        assert page.locator(".image-import-badge", has_text="Optimized").is_visible()
        page.keyboard.press("Enter")
        page.wait_for_selector(".card.card-image-only")

        # Large noisy PNG (> 1 MB) gets compressed under 1 MB automatically
        _dispatch_paste_image(
            page,
            width=900,
            height=900,
            mime="image/png",
            name="huge.png",
            noisy=True,
        )
        page.wait_for_selector("#image-import-modal-overlay.open")
        assert page.locator(".image-import-badge", has_text="Optimized").is_visible()
        page.keyboard.press("Enter")
        page.wait_for_function(
            "() => document.querySelectorAll('.card.card-image-only').length === 2"
        )

        # Shared read-only view renders photo cards without title or visible color dots
        shared_page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
        try:
            shared_page.goto(f"{live_server}/share/{seed['share_token']}", wait_until="networkidle")
            shared_page.wait_for_selector(".card.card-image-only")
            assert shared_page.locator(".card.card-image-only").count() == 2
            assert shared_page.locator(".card.card-image-only .card-title").count() == 0
            assert shared_page.locator(".card.card-image-only .card-colors").count() == 0
        finally:
            shared_page.context.close()
    finally:
        page.context.close()


def test_image_only_card_resize_preserves_aspect_ratio_and_shift_free(
    client: Any, live_server: str, browser: Browser, upload_dir: Path
) -> None:
    seed = _seed_board(client)
    page = _open_board(browser, live_server, seed)
    try:
        _dispatch_paste_image(page, width=400, height=200, mime="image/png", name="ratio.png")
        page.wait_for_selector("#image-import-modal-overlay.open")
        page.keyboard.press("Enter")
        page.wait_for_selector(".card.card-image-only")

        photo = page.locator(".card.card-image-only")
        photo.click()
        page.wait_for_selector(".card.card-image-only.selected")
        start_box = photo.bounding_box()
        assert start_box is not None
        start_ratio = start_box["width"] / start_box["height"]

        handle = photo.locator(".resize-se")
        hbox = handle.bounding_box()
        assert hbox is not None
        hx = hbox["x"] + hbox["width"] / 2
        hy = hbox["y"] + hbox["height"] / 2

        # Default drag keeps aspect ratio
        page.mouse.move(hx, hy)
        page.mouse.down()
        page.mouse.move(hx + 100, hy + 10)
        page.mouse.up()
        after_prop = photo.bounding_box()
        assert after_prop is not None
        prop_ratio = after_prop["width"] / after_prop["height"]
        assert abs(prop_ratio - start_ratio) < 0.12

        # Shift drag allows free resize
        hbox2 = handle.bounding_box()
        assert hbox2 is not None
        hx2 = hbox2["x"] + hbox2["width"] / 2
        hy2 = hbox2["y"] + hbox2["height"] / 2
        page.keyboard.down("Shift")
        page.mouse.move(hx2, hy2)
        page.mouse.down()
        page.mouse.move(hx2 + 20, hy2 + 160)
        page.mouse.up()
        page.keyboard.up("Shift")
        after_free = photo.bounding_box()
        assert after_free is not None
        free_ratio = after_free["width"] / after_free["height"]
        assert abs(free_ratio - prop_ratio) > 0.25
    finally:
        page.context.close()
