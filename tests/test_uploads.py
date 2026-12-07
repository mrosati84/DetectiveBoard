"""Tests for hardened card image uploads, serving, and orphan cleanup."""

import io
from pathlib import Path
from typing import cast

import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app import app
from detectiveboard.services.uploads import delete_upload_file
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

VALID_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR-fake-png-payload"
VALID_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00-fake-jpeg-payload"


def _json(resp: TestResponse) -> dict[str, object]:
    return cast("dict[str, object]", resp.get_json())


def _register(
    client: FlaskClient,
    username: str = "detective",
    password: str = "secret123",
) -> str:
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 201
    return extract_auth_cookie(resp)


def _auth(token: str) -> dict[str, str]:
    return auth_cookie_header(token)


def _create_board(client: FlaskClient, token: str, name: str = "Case Board") -> int:
    resp = client.post(
        "/api/boards",
        json={"name": name},
        headers=_auth(token),
    )
    assert resp.status_code == 201
    return cast("int", _json(resp)["id"])


def _create_card_with_image(
    client: FlaskClient,
    token: str,
    board_id: int,
    *,
    title: str = "Suspect",
    payload: bytes = VALID_PNG,
    filename: str = "suspect.png",
) -> dict[str, object]:
    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": title, "image": (io.BytesIO(payload), filename)},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 201
    return _json(resp)


@pytest.fixture
def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    custom_uploads = tmp_path / "custom_uploads"
    custom_uploads.mkdir()
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(custom_uploads))
    return custom_uploads


# --------------------------------------------------------------------------- #
# Valid uploads & consistent serving from UPLOAD_FOLDER
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("payload", "filename", "expected_ext"),
    [
        (VALID_PNG, "clue.png", ".png"),
        (VALID_JPEG, "photo.jpg", ".jpg"),
        (VALID_JPEG, "photo.jpeg", ".jpg"),
        (VALID_PNG, "CLUE.PNG", ".png"),
    ],
)
def test_valid_image_upload_and_serving_from_custom_upload_folder(
    client: FlaskClient,
    upload_dir: Path,
    payload: bytes,
    filename: str,
    expected_ext: str,
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    card = _create_card_with_image(
        client, token, board_id, payload=payload, filename=filename
    )
    image_path = cast("str", card["image_path"])
    assert image_path.startswith("/static/uploads/")
    assert image_path.endswith(expected_ext)

    stored_name = image_path.removeprefix("/static/uploads/")
    stored_file = upload_dir / stored_name
    assert stored_file.is_file()
    # Stream position must have been reset so the saved file is completely intact.
    assert stored_file.read_bytes() == payload

    # Served directly from the configured UPLOAD_FOLDER (not default static/uploads/).
    serve_resp = client.get(image_path)
    assert serve_resp.status_code == 200
    assert serve_resp.data == payload


def test_serve_uploaded_image_rejects_traversal_and_missing(
    client: FlaskClient, upload_dir: Path
) -> None:
    assert client.get("/static/uploads/does-not-exist.png").status_code == 404
    assert client.get("/static/uploads/sub/nested.png").status_code == 404
    assert client.get("/static/uploads/..%2Fapp.py").status_code == 404


# --------------------------------------------------------------------------- #
# Content / magic-byte validation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("payload", "filename"),
    [
        (b"just plain text", "fake.jpg"),
        (b"just plain text", "fake.png"),
        (b"<html><body>xss</body></html>", "evil.jpg"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "vector.png"),
        (b"GIF89a\x01\x00\x01\x00", "anim.jpg"),
        (b"GIF89a\x01\x00\x01\x00", "anim.png"),
        (b"", "empty.png"),
        (b"", "empty.jpg"),
        # Mismatched extension vs actual magic bytes
        (VALID_PNG, "actually_png.jpg"),
        (VALID_JPEG, "actually_jpg.png"),
        # Unsupported extension even with valid bytes
        (VALID_PNG, "valid.gif"),
        (VALID_PNG, "noextension"),
    ],
)
def test_spoofed_or_invalid_image_rejected_without_saving(
    client: FlaskClient,
    upload_dir: Path,
    payload: bytes,
    filename: str,
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Bad Card", "image": (io.BytesIO(payload), filename)},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 400
    body = _json(resp)
    assert isinstance(body.get("error"), str)
    assert list(upload_dir.iterdir()) == []


# --------------------------------------------------------------------------- #
# Orphan file cleanup on replace, remove, card delete, and board delete
# --------------------------------------------------------------------------- #


def test_replacing_card_image_removes_previous_file(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    card = _create_card_with_image(
        client, token, board_id, payload=VALID_PNG, filename="first.png"
    )
    card_id = cast("int", card["id"])
    first_path = cast("str", card["image_path"])
    first_file = upload_dir / first_path.removeprefix("/static/uploads/")
    assert first_file.is_file()

    resp = client.put(
        f"/api/cards/{card_id}",
        data={
            "title": "Suspect Updated",
            "image": (io.BytesIO(VALID_JPEG), "second.jpg"),
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 200
    second_path = cast("str", _json(resp)["image_path"])
    assert second_path != first_path

    second_file = upload_dir / second_path.removeprefix("/static/uploads/")
    assert not first_file.exists()
    assert second_file.is_file()
    assert client.get(second_path).data == VALID_JPEG
    assert client.get(first_path).status_code == 404


def test_failed_image_replacement_preserves_existing_file(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    card = _create_card_with_image(
        client, token, board_id, payload=VALID_PNG, filename="original.png"
    )
    card_id = cast("int", card["id"])
    orig_path = cast("str", card["image_path"])
    orig_file = upload_dir / orig_path.removeprefix("/static/uploads/")

    resp = client.put(
        f"/api/cards/{card_id}",
        data={
            "title": "Suspect",
            "image": (io.BytesIO(b"not-an-image"), "spoof.png"),
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert orig_file.is_file()
    assert list(upload_dir.iterdir()) == [orig_file]


def test_remove_image_multipart_removes_file(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    card = _create_card_with_image(client, token, board_id)
    card_id = cast("int", card["id"])
    image_path = cast("str", card["image_path"])
    stored_file = upload_dir / image_path.removeprefix("/static/uploads/")
    assert stored_file.is_file()

    resp = client.put(
        f"/api/cards/{card_id}",
        data={"title": "Suspect", "remove_image": "true"},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert _json(resp)["image_path"] is None
    assert not stored_file.exists()


def test_remove_image_json_removes_file(client: FlaskClient, upload_dir: Path) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    card = _create_card_with_image(client, token, board_id)
    card_id = cast("int", card["id"])
    image_path = cast("str", card["image_path"])
    stored_file = upload_dir / image_path.removeprefix("/static/uploads/")
    assert stored_file.is_file()

    resp = client.put(
        f"/api/cards/{card_id}",
        json={"remove_image": True},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert _json(resp)["image_path"] is None
    assert not stored_file.exists()


def test_delete_card_removes_image_file(client: FlaskClient, upload_dir: Path) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    card = _create_card_with_image(client, token, board_id)
    card_id = cast("int", card["id"])
    image_path = cast("str", card["image_path"])
    stored_file = upload_dir / image_path.removeprefix("/static/uploads/")
    assert stored_file.is_file()

    resp = client.delete(f"/api/cards/{card_id}", headers=_auth(token))
    assert resp.status_code == 200
    assert not stored_file.exists()


def test_delete_board_removes_only_its_cards_images(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_1 = _create_board(client, token, name="Board 1")
    board_2 = _create_board(client, token, name="Board 2")

    card_1a = _create_card_with_image(
        client, token, board_1, title="C1A", payload=VALID_PNG, filename="a.png"
    )
    card_1b = _create_card_with_image(
        client, token, board_1, title="C1B", payload=VALID_JPEG, filename="b.jpg"
    )
    card_2 = _create_card_with_image(
        client, token, board_2, title="C2", payload=VALID_PNG, filename="c.png"
    )

    file_1a = upload_dir / cast("str", card_1a["image_path"]).removeprefix(
        "/static/uploads/"
    )
    file_1b = upload_dir / cast("str", card_1b["image_path"]).removeprefix(
        "/static/uploads/"
    )
    file_2 = upload_dir / cast("str", card_2["image_path"]).removeprefix(
        "/static/uploads/"
    )
    assert file_1a.is_file() and file_1b.is_file() and file_2.is_file()

    resp = client.delete(f"/api/boards/{board_1}", headers=_auth(token))
    assert resp.status_code == 200

    assert not file_1a.exists()
    assert not file_1b.exists()
    assert file_2.is_file()


def test_missing_file_on_disk_is_handled_gracefully(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    card = _create_card_with_image(client, token, board_id)
    card_id = cast("int", card["id"])
    image_path = cast("str", card["image_path"])
    stored_file = upload_dir / image_path.removeprefix("/static/uploads/")
    stored_file.unlink()

    # Replacing an already-missing file succeeds.
    replace_resp = client.put(
        f"/api/cards/{card_id}",
        data={"title": "Still Works", "image": (io.BytesIO(VALID_JPEG), "new.jpg")},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert replace_resp.status_code == 200
    new_path = cast("str", _json(replace_resp)["image_path"])
    new_file = upload_dir / new_path.removeprefix("/static/uploads/")
    new_file.unlink()

    # Deleting a card whose file is already missing succeeds.
    del_resp = client.delete(f"/api/cards/{card_id}", headers=_auth(token))
    assert del_resp.status_code == 200


# --------------------------------------------------------------------------- #
# Direct unit tests for delete_upload_file safety
# --------------------------------------------------------------------------- #


def test_delete_upload_file_safety(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("keep me")

    assert delete_upload_file(None, str(uploads)) is False
    assert delete_upload_file("", str(uploads)) is False
    assert delete_upload_file("https://example.com/a.png", str(uploads)) is False
    assert delete_upload_file("/static/img/logo.png", str(uploads)) is False
    assert delete_upload_file("/static/uploads/../secret.txt", str(uploads)) is False
    assert delete_upload_file("/static/uploads/..", str(uploads)) is False
    assert delete_upload_file("/static/uploads/missing.png", str(uploads)) is False
    assert outside.is_file()

    # Symlink escaping upload_folder must not be deleted.
    escape_link = uploads / "escape.png"
    escape_link.symlink_to(outside)
    assert delete_upload_file("/static/uploads/escape.png", str(uploads)) is False
    assert outside.is_file()
