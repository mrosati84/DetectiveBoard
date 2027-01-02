"""Tests for batch copy-paste endpoint, safe image duplication, quotas, IDOR, and realtime sync."""

import io
from pathlib import Path
from typing import cast

import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app import app
from detectiveboard.config import MAX_PASTE_ITEMS
from detectiveboard.extensions import socketio
from detectiveboard.services import paste as paste_service
from detectiveboard.services.uploads import duplicate_upload_file
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

VALID_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR-fake-png-payload"
VALID_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00-fake-jpeg-payload"


def _json(resp: TestResponse) -> dict[str, object]:
    return cast("dict[str, object]", resp.get_json())


def _register(
    client: FlaskClient,
    username: str,
    password: str = "password123",
) -> tuple[str, int]:
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = _json(resp)
    user = cast("dict[str, object]", body["user"])
    return extract_auth_cookie(resp), cast("int", user["id"])


def _headers(token: str, sid: str | None = None) -> dict[str, str]:
    extra = {"X-Socket-ID": sid} if sid else None
    return auth_cookie_header(token, extra)


def _create_board(client: FlaskClient, token: str, name: str = "Case Board") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_headers(token))
    assert resp.status_code == 201
    return cast("int", _json(resp)["id"])


def _create_card_with_image(
    client: FlaskClient,
    token: str,
    board_id: int,
    *,
    title: str | None = "Suspect",
    description: str | None = None,
    payload: bytes = VALID_PNG,
    filename: str = "suspect.png",
) -> dict[str, object]:
    data: dict[str, object] = {"image": (io.BytesIO(payload), filename)}
    if title is not None:
        data["title"] = title
    if description is not None:
        data["description"] = description
    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data=data,
        content_type="multipart/form-data",
        headers=_headers(token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return _json(resp)


def _ws_sid(ws_client: object) -> str:
    eio_sid = getattr(ws_client, "eio_sid", None)
    assert isinstance(eio_sid, str) and eio_sid
    sid = socketio.server.manager.sid_from_eio_sid(eio_sid, "/")
    assert isinstance(sid, str) and sid
    return sid


def _received_by_name(ws_client: object, event_name: str) -> list[dict[str, object]]:
    received = ws_client.get_received()  # type: ignore[attr-defined]
    return [msg for msg in received if msg["name"] == event_name]


@pytest.fixture
def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    custom_uploads = tmp_path / "paste_uploads"
    custom_uploads.mkdir()
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(custom_uploads))
    return custom_uploads


# --------------------------------------------------------------------------- #
# Unit tests for duplicate_upload_file
# --------------------------------------------------------------------------- #


def test_duplicate_upload_file_valid_and_safety(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    outside = tmp_path / "secret.png"
    outside.write_bytes(VALID_PNG)

    png_file = uploads / "source.PNG"
    png_file.write_bytes(VALID_PNG)
    jpeg_file = uploads / "photo.jpeg"
    jpeg_file.write_bytes(VALID_JPEG)
    bad_ext = uploads / "note.txt"
    bad_ext.write_text("nope")

    dup_png = duplicate_upload_file("/static/uploads/source.PNG", str(uploads))
    assert dup_png is not None
    assert dup_png.startswith("/static/uploads/")
    assert dup_png.endswith(".png")
    assert dup_png != "/static/uploads/source.PNG"
    assert (uploads / dup_png.removeprefix("/static/uploads/")).read_bytes() == VALID_PNG

    dup_jpg = duplicate_upload_file("/static/uploads/photo.jpeg", str(uploads))
    assert dup_jpg is not None
    assert dup_jpg.endswith(".jpg")
    assert (uploads / dup_jpg.removeprefix("/static/uploads/")).read_bytes() == VALID_JPEG

    # Reject invalid, missing, traversal, unsupported extension, and escaping symlinks.
    assert duplicate_upload_file(None, str(uploads)) is None
    assert duplicate_upload_file("", str(uploads)) is None
    assert duplicate_upload_file("https://example.com/a.png", str(uploads)) is None
    assert duplicate_upload_file("/static/uploads/missing.png", str(uploads)) is None
    assert duplicate_upload_file("/static/uploads/../secret.png", str(uploads)) is None
    assert duplicate_upload_file("/static/uploads/..", str(uploads)) is None
    assert duplicate_upload_file("/static/uploads/note.txt", str(uploads)) is None

    escape_link = uploads / "escape.png"
    escape_link.symlink_to(outside)
    assert duplicate_upload_file("/static/uploads/escape.png", str(uploads)) is None


# --------------------------------------------------------------------------- #
# Single & multi-item paste, fields, relative z-index, and image independence
# --------------------------------------------------------------------------- #


def test_multi_item_paste_preserves_fields_and_relative_z_index(
    client: FlaskClient, upload_dir: Path
) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)

    # Seed an existing card so pasted items must stack strictly above it.
    existing = client.post(
        f"/api/boards/{board_id}/cards",
        json={"title": "Base", "pos_x": 10, "pos_y": 10},
        headers=_headers(token),
    )
    assert existing.status_code == 201
    base_z = cast("int", _json(existing)["z_index"])

    resp = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [
                {
                    "client_key": "c1",
                    "title": "Suspect A",
                    "description": "Details A",
                    "pos_x": 120.5,
                    "pos_y": 240.25,
                    "pin_position": "left",
                    "inactive": True,
                    "color": "#f5e6c8",
                    "width": 300,
                    "height": 180,
                    "z_index": 30,
                }
            ],
            "notes": [
                {
                    "client_key": "n1",
                    "content": "  keep leading/trailing whitespace\nline 2  ",
                    "pos_x": 50,
                    "pos_y": 60,
                    "width": 220,
                    "height": 150,
                    "z_index": 10,
                }
            ],
            "symbols": [
                {
                    "client_key": "s1",
                    "symbol_type": "circle",
                    "color": "#2e8b57",
                    "pos_x": 300,
                    "pos_y": 310,
                    "width": 160,
                    "height": 160,
                    "rotation": 45.5,
                    "z_index": 20,
                }
            ],
        },
        headers=_headers(token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = _json(resp)
    cards = cast("list[dict[str, object]]", body["cards"])
    notes = cast("list[dict[str, object]]", body["notes"])
    symbols = cast("list[dict[str, object]]", body["symbols"])
    connections = cast("list[dict[str, object]]", body["connections"])

    assert len(cards) == 1
    assert len(notes) == 1
    assert len(symbols) == 1
    assert connections == []

    card = cards[0]
    assert card["title"] == "Suspect A"
    assert card["description"] == "Details A"
    assert card["pos_x"] == 120.5
    assert card["pos_y"] == 240.25
    assert card["pin_position"] == "left"
    assert card["inactive"] is True
    assert card["color"] == "#f5e6c8"
    assert card["width"] == 300.0
    assert card["height"] == 180.0
    assert card["image_path"] is None

    note = notes[0]
    assert note["content"] == "  keep leading/trailing whitespace\nline 2  "
    assert note["width"] == 220.0
    assert note["height"] == 150.0

    sym = symbols[0]
    assert sym["symbol_type"] == "circle"
    assert sym["color"] == "#2e8b57"
    assert sym["width"] == 160.0
    assert sym["height"] == 160.0
    assert sym["rotation"] == 45.5

    # Relative order: note (10) < symbol (20) < card (30), all above base_z.
    note_z = cast("int", note["z_index"])
    sym_z = cast("int", sym["z_index"])
    card_z = cast("int", card["z_index"])
    assert base_z < note_z < sym_z < card_z


def test_paste_duplicates_image_and_photo_only_card_independently(
    client: FlaskClient, upload_dir: Path
) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)

    orig_with_title = _create_card_with_image(
        client, token, board_id, title="With Image", payload=VALID_PNG, filename="a.png"
    )
    orig_photo_only = _create_card_with_image(
        client, token, board_id, title=None, payload=VALID_JPEG, filename="b.jpg"
    )

    paste_resp = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [
                {
                    "client_key": "c1",
                    "title": "With Image",
                    "pos_x": 100,
                    "pos_y": 100,
                    "source_card_id": orig_with_title["id"],
                },
                {
                    "client_key": "c2",
                    "title": None,
                    "pos_x": 300,
                    "pos_y": 100,
                    "source_card_id": orig_photo_only["id"],
                },
            ]
        },
        headers=_headers(token),
    )
    assert paste_resp.status_code == 201, paste_resp.get_data(as_text=True)
    pasted_cards = cast("list[dict[str, object]]", _json(paste_resp)["cards"])
    assert len(pasted_cards) == 2

    dup_path_1 = cast("str", pasted_cards[0]["image_path"])
    dup_path_2 = cast("str", pasted_cards[1]["image_path"])
    orig_path_1 = cast("str", orig_with_title["image_path"])
    orig_path_2 = cast("str", orig_photo_only["image_path"])

    assert dup_path_1 and dup_path_1 != orig_path_1 and dup_path_1.endswith(".png")
    assert dup_path_2 and dup_path_2 != orig_path_2 and dup_path_2.endswith(".jpg")
    assert pasted_cards[1]["title"] is None

    # Deleting both originals leaves the copied image files intact and servable.
    assert (
        client.delete(
            f"/api/cards/{orig_with_title['id']}", headers=_headers(token)
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/cards/{orig_photo_only['id']}", headers=_headers(token)
        ).status_code
        == 200
    )

    assert client.get(orig_path_1).status_code == 404
    assert client.get(orig_path_2).status_code == 404
    r1 = client.get(dup_path_1)
    r2 = client.get(dup_path_2)
    assert r1.status_code == 200 and r1.data == VALID_PNG
    assert r2.status_code == 200 and r2.data == VALID_JPEG


def test_paste_gracefully_handles_missing_source_card_or_file(
    client: FlaskClient, upload_dir: Path
) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)

    card_missing_file = _create_card_with_image(
        client, token, board_id, title="Vanished", payload=VALID_PNG, filename="gone.png"
    )
    stored = upload_dir / cast("str", card_missing_file["image_path"]).removeprefix(
        "/static/uploads/"
    )
    stored.unlink()

    resp = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [
                {
                    "title": "From Missing File",
                    "pos_x": 100,
                    "pos_y": 100,
                    "source_card_id": card_missing_file["id"],
                },
                {
                    "title": "From Missing Card",
                    "pos_x": 200,
                    "pos_y": 100,
                    "source_card_id": 999999,
                },
            ]
        },
        headers=_headers(token),
    )
    assert resp.status_code == 201
    cards = cast("list[dict[str, object]]", _json(resp)["cards"])
    assert len(cards) == 2
    assert cards[0]["image_path"] is None
    assert cards[1]["image_path"] is None


# --------------------------------------------------------------------------- #
# Internal connections preservation & validation
# --------------------------------------------------------------------------- #


def test_paste_preserves_and_deduplicates_internal_connections(
    client: FlaskClient, upload_dir: Path
) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)

    resp = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [
                {"client_key": "a", "title": "A", "pos_x": 10, "pos_y": 10},
                {"client_key": "b", "title": "B", "pos_x": 200, "pos_y": 10},
                {"client_key": "c", "title": "C", "pos_x": 400, "pos_y": 10},
            ],
            "connections": [
                {"from_key": "b", "to_key": "a"},
                {"from_key": "a", "to_key": "b"},  # duplicate reversed pair
                {"from_key": "b", "to_key": "c"},
            ],
        },
        headers=_headers(token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = _json(resp)
    cards = cast("list[dict[str, object]]", body["cards"])
    connections = cast("list[dict[str, object]]", body["connections"])
    assert len(connections) == 2

    id_a, id_b, id_c = (cast("int", c["id"]) for c in cards)
    pairs = {
        (cast("int", conn["card_id_1"]), cast("int", conn["card_id_2"]))
        for conn in connections
    }
    assert all(c1 < c2 for c1, c2 in pairs)
    assert pairs == {(min(id_a, id_b), max(id_a, id_b)), (min(id_b, id_c), max(id_b, id_c))}


def test_paste_rejects_self_and_unknown_connections(
    client: FlaskClient, upload_dir: Path
) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)

    self_conn = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [{"client_key": "a", "title": "A", "pos_x": 10, "pos_y": 10}],
            "connections": [{"from_key": "a", "to_key": "a"}],
        },
        headers=_headers(token),
    )
    assert self_conn.status_code == 400

    unknown_conn = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [{"client_key": "a", "title": "A", "pos_x": 10, "pos_y": 10}],
            "connections": [{"from_key": "a", "to_key": "missing"}],
        },
        headers=_headers(token),
    )
    assert unknown_conn.status_code == 400


# --------------------------------------------------------------------------- #
# Cross-board paste, collaborator access, and IDOR protection
# --------------------------------------------------------------------------- #


def test_cross_board_paste_and_idor_protection(
    client: FlaskClient, upload_dir: Path
) -> None:
    alice_token, _ = _register(client, "alice")
    bob_token, _ = _register(client, "bob")

    board_a = _create_board(client, alice_token, "Board A")
    board_b = _create_board(client, alice_token, "Board B")
    bob_board = _create_board(client, bob_token, "Bob Board")

    alice_card = _create_card_with_image(
        client, alice_token, board_a, title="Secret Evidence", payload=VALID_PNG
    )
    alice_img_path = cast("str", alice_card["image_path"])

    # Alice can paste from her Board A to her Board B (including image copy).
    cross_resp = client.post(
        f"/api/boards/{board_b}/paste",
        json={
            "cards": [
                {
                    "title": "Secret Evidence",
                    "pos_x": 50,
                    "pos_y": 50,
                    "source_card_id": alice_card["id"],
                }
            ]
        },
        headers=_headers(alice_token),
    )
    assert cross_resp.status_code == 201
    copied_img = cast(
        "str", cast("list[dict[str, object]]", _json(cross_resp)["cards"])[0]["image_path"]
    )
    assert copied_img and copied_img != alice_img_path

    files_before_idor = set(upload_dir.iterdir())

    # Bob cannot paste into Alice's board.
    unauth = client.post(
        f"/api/boards/{board_a}/paste",
        json={"cards": [{"title": "Intrude", "pos_x": 0, "pos_y": 0}]},
        headers=_headers(bob_token),
    )
    assert unauth.status_code == 404

    # Bob cannot exfiltrate Alice's card image via source_card_id into his own board.
    idor_resp = client.post(
        f"/api/boards/{bob_board}/paste",
        json={
            "cards": [
                {
                    "title": "IDOR Attempt",
                    "pos_x": 20,
                    "pos_y": 20,
                    "source_card_id": alice_card["id"],
                }
            ]
        },
        headers=_headers(bob_token),
    )
    assert idor_resp.status_code == 201
    idor_card = cast("list[dict[str, object]]", _json(idor_resp)["cards"])[0]
    assert idor_card["image_path"] is None
    assert set(upload_dir.iterdir()) == files_before_idor
    assert client.get(alice_img_path).status_code == 200

    # After adding Bob as collaborator on Board B, Bob can paste onto Board B.
    collab_add = client.post(
        f"/api/boards/{board_b}/collaborators",
        json={"usernames": ["bob"]},
        headers=_headers(alice_token),
    )
    assert collab_add.status_code == 201
    collab_paste = client.post(
        f"/api/boards/{board_b}/paste",
        json={"notes": [{"content": "Collab note", "pos_x": 10, "pos_y": 20}]},
        headers=_headers(bob_token),
    )
    assert collab_paste.status_code == 201


# --------------------------------------------------------------------------- #
# Validation, limits, quotas, and rollback cleanup
# --------------------------------------------------------------------------- #


def test_paste_validation_and_limits(client: FlaskClient, upload_dir: Path) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)

    empty = client.post(
        f"/api/boards/{board_id}/paste",
        json={"cards": [], "notes": [], "symbols": []},
        headers=_headers(token),
    )
    assert empty.status_code == 400

    too_many = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "notes": [
                {"content": f"n{i}", "pos_x": i, "pos_y": i}
                for i in range(MAX_PASTE_ITEMS + 1)
            ]
        },
        headers=_headers(token),
    )
    assert too_many.status_code == 400

    bad_card = client.post(
        f"/api/boards/{board_id}/paste",
        json={"cards": [{"title": "X", "pos_x": 1, "pos_y": 1, "color": "#123456"}]},
        headers=_headers(token),
    )
    assert bad_card.status_code == 400

    bad_symbol = client.post(
        f"/api/boards/{board_id}/paste",
        json={"symbols": [{"symbol_type": "invalid", "pos_x": 1, "pos_y": 1}]},
        headers=_headers(token),
    )
    assert bad_symbol.status_code == 400

    missing_title_and_source = client.post(
        f"/api/boards/{board_id}/paste",
        json={"cards": [{"title": None, "pos_x": 1, "pos_y": 1}]},
        headers=_headers(token),
    )
    assert missing_title_and_source.status_code == 400

    dup_keys = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [
                {"client_key": "k", "title": "A", "pos_x": 1, "pos_y": 1},
                {"client_key": "k", "title": "B", "pos_x": 2, "pos_y": 2},
            ]
        },
        headers=_headers(token),
    )
    assert dup_keys.status_code == 400


def test_paste_enforces_quotas_atomically_without_orphan_files(
    client: FlaskClient, upload_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "MAX_CARDS_PER_BOARD", 2)
    monkeypatch.setitem(app.config, "MAX_NOTES_PER_BOARD", 1)
    monkeypatch.setitem(app.config, "MAX_SYMBOLS_PER_BOARD", 1)

    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)
    src = _create_card_with_image(client, token, board_id, title="Src")
    initial_files = set(upload_dir.iterdir())

    # Exceeding card quota fails atomically without creating note/symbol/files.
    card_overflow = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [
                {"title": "C1", "pos_x": 10, "pos_y": 10, "source_card_id": src["id"]},
                {"title": "C2", "pos_x": 20, "pos_y": 20},
            ],
            "notes": [{"content": "Should not insert", "pos_x": 0, "pos_y": 0}],
        },
        headers=_headers(token),
    )
    assert card_overflow.status_code == 400
    assert set(upload_dir.iterdir()) == initial_files

    board_data = _json(client.get(f"/api/boards/{board_id}", headers=_headers(token)))
    assert len(cast("list[object]", board_data["cards"])) == 1
    assert len(cast("list[object]", board_data["notes"])) == 0

    # Exceeding note quota fails atomically.
    note_overflow = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [{"title": "C1", "pos_x": 10, "pos_y": 10, "source_card_id": src["id"]}],
            "notes": [
                {"content": "N1", "pos_x": 0, "pos_y": 0},
                {"content": "N2", "pos_x": 1, "pos_y": 1},
            ],
        },
        headers=_headers(token),
    )
    assert note_overflow.status_code == 400
    assert set(upload_dir.iterdir()) == initial_files

    # Exceeding symbol quota fails atomically.
    symbol_overflow = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [{"title": "C1", "pos_x": 10, "pos_y": 10, "source_card_id": src["id"]}],
            "symbols": [
                {"symbol_type": "x", "pos_x": 0, "pos_y": 0},
                {"symbol_type": "circle", "pos_x": 10, "pos_y": 10},
            ],
        },
        headers=_headers(token),
    )
    assert symbol_overflow.status_code == 400
    assert set(upload_dir.iterdir()) == initial_files


def test_paste_cleans_up_duplicated_files_on_db_error(
    client: FlaskClient, upload_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)
    src = _create_card_with_image(client, token, board_id, title="Src")
    initial_files = set(upload_dir.iterdir())

    real_duplicate = paste_service.duplicate_upload_file
    calls = {"count": 0}

    def _duplicate_then_boom(image_path: str | None, folder: str) -> str | None:
        calls["count"] += 1
        if calls["count"] == 1:
            return real_duplicate(image_path, folder)
        raise RuntimeError("Simulated mid-paste failure")

    monkeypatch.setattr(paste_service, "duplicate_upload_file", _duplicate_then_boom)

    app.config["PROPAGATE_EXCEPTIONS"] = False
    try:
        resp = client.post(
            f"/api/boards/{board_id}/paste",
            json={
                "cards": [
                    {"title": "C1", "pos_x": 10, "pos_y": 10, "source_card_id": src["id"]},
                    {"title": "C2", "pos_x": 20, "pos_y": 20, "source_card_id": src["id"]},
                ]
            },
            headers=_headers(token),
        )
        assert resp.status_code == 500
    finally:
        app.config["PROPAGATE_EXCEPTIONS"] = None

    assert calls["count"] == 2
    assert set(upload_dir.iterdir()) == initial_files


# --------------------------------------------------------------------------- #
# Real-time Socket.IO broadcast
# --------------------------------------------------------------------------- #


def test_paste_broadcasts_items_pasted_and_skips_sender(
    client: FlaskClient, upload_dir: Path
) -> None:
    owner_token, _ = _register(client, "owner")
    collab_token, _ = _register(client, "collab")
    board_id = _create_board(client, owner_token, "Shared Paste Board")
    assert (
        client.post(
            f"/api/boards/{board_id}/collaborators",
            json={"usernames": ["collab"]},
            headers=_headers(owner_token),
        ).status_code
        == 201
    )

    ws_owner = socketio.test_client(app, headers=auth_cookie_header(owner_token))
    ws_collab = socketio.test_client(app, headers=auth_cookie_header(collab_token))
    assert ws_owner.is_connected() and ws_collab.is_connected()

    owner_sid = _ws_sid(ws_owner)
    assert ws_owner.emit("board:join", {"board_id": board_id}, callback=True)["ok"]
    assert ws_collab.emit("board:join", {"board_id": board_id}, callback=True)["ok"]
    ws_owner.get_received()
    ws_collab.get_received()

    resp = client.post(
        f"/api/boards/{board_id}/paste",
        json={
            "cards": [
                {"client_key": "c1", "title": "Pasted 1", "pos_x": 100, "pos_y": 100},
                {"client_key": "c2", "title": "Pasted 2", "pos_x": 300, "pos_y": 100},
            ],
            "notes": [{"client_key": "n1", "content": "Note", "pos_x": 100, "pos_y": 250}],
            "symbols": [
                {"client_key": "s1", "symbol_type": "star", "pos_x": 200, "pos_y": 200}
            ],
            "connections": [{"from_key": "c1", "to_key": "c2"}],
        },
        headers=_headers(owner_token, sid=owner_sid),
    )
    assert resp.status_code == 201

    assert _received_by_name(ws_owner, "items:pasted") == []
    events = _received_by_name(ws_collab, "items:pasted")
    assert len(events) == 1
    payload = cast("dict[str, object]", events[0]["args"][0])  # type: ignore[index]
    assert payload["board_id"] == board_id
    assert len(cast("list[object]", payload["cards"])) == 2
    assert len(cast("list[object]", payload["notes"])) == 1
    assert len(cast("list[object]", payload["symbols"])) == 1
    assert len(cast("list[object]", payload["connections"])) == 1
