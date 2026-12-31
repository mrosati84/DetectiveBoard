"""Backend tests for image-only cards, partial image updates, and card invariants."""

import io
from pathlib import Path
from typing import cast

import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app import app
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


def _create_board(client: FlaskClient, token: str, name: str = "Photo Case") -> int:
    resp = client.post(
        "/api/boards",
        json={"name": name},
        headers=_auth(token),
    )
    assert resp.status_code == 201
    return cast("int", _json(resp)["id"])


@pytest.fixture
def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    custom_uploads = tmp_path / "custom_uploads"
    custom_uploads.mkdir()
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(custom_uploads))
    return custom_uploads


def test_create_image_only_card_without_title_and_with_dimensions(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "image": (io.BytesIO(VALID_PNG), "screenshot.png"),
            "pos_x": "120",
            "pos_y": "240",
            "width": "340",
            "height": "220",
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 201
    card = _json(resp)
    assert card["title"] is None
    assert card["description"] is None
    assert cast("str", card["image_path"]).startswith("/static/uploads/")
    assert card["pos_x"] == 120.0
    assert card["pos_y"] == 240.0
    assert card["width"] == 340.0
    assert card["height"] == 220.0

    stored_name = cast("str", card["image_path"]).removeprefix("/static/uploads/")
    assert (upload_dir / stored_name).is_file()


def test_create_image_only_card_with_whitespace_title_normalizes_to_none(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "   ",
            "image": (io.BytesIO(VALID_JPEG), "snap.jpg"),
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 201
    card = _json(resp)
    assert card["title"] is None
    assert cast("str", card["image_path"]).endswith(".jpg")


def test_create_image_only_card_validates_dimension_bounds(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "image": (io.BytesIO(VALID_PNG), "too_wide.png"),
            "width": "9999",
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert list(upload_dir.iterdir()) == []


def test_create_card_without_title_and_without_image_rejected(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"description": "Missing both"},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert _json(resp) == {"error": "Title is required"}
    assert list(upload_dir.iterdir()) == []


def test_partial_image_update_preserves_other_card_fields_and_cleans_old_file(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    create_resp = client.post(
        f"/api/boards/{board_id}/cards",
        json={
            "title": "Key Witness",
            "description": "Seen near harbor",
            "pin_position": "left",
            "inactive": True,
            "color": "#f5e6c8",
        },
        headers=_auth(token),
    )
    assert create_resp.status_code == 201
    card_id = cast("int", _json(create_resp)["id"])

    # Attach first image with image-only multipart PUT
    attach_resp = client.put(
        f"/api/cards/{card_id}",
        data={"image": (io.BytesIO(VALID_PNG), "witness.png")},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert attach_resp.status_code == 200
    attached = _json(attach_resp)
    assert attached["title"] == "Key Witness"
    assert attached["description"] == "Seen near harbor"
    assert attached["pin_position"] == "left"
    assert attached["inactive"] is True
    assert attached["color"] == "#f5e6c8"
    first_path = cast("str", attached["image_path"])
    first_file = upload_dir / first_path.removeprefix("/static/uploads/")
    assert first_file.is_file()

    # Replace image with another image-only multipart PUT
    replace_resp = client.put(
        f"/api/cards/{card_id}",
        data={"image": (io.BytesIO(VALID_JPEG), "witness2.jpg")},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert replace_resp.status_code == 200
    replaced = _json(replace_resp)
    assert replaced["title"] == "Key Witness"
    assert replaced["inactive"] is True
    second_path = cast("str", replaced["image_path"])
    second_file = upload_dir / second_path.removeprefix("/static/uploads/")
    assert not first_file.exists()
    assert second_file.is_file()


def test_convert_between_full_card_and_image_only_card(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    create_resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Evidence Photo",
            "image": (io.BytesIO(VALID_PNG), "ev.png"),
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert create_resp.status_code == 201
    card_id = cast("int", _json(create_resp)["id"])

    # Convert to image-only via multipart empty title
    to_photo_resp = client.put(
        f"/api/cards/{card_id}",
        data={"title": ""},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert to_photo_resp.status_code == 200
    assert _json(to_photo_resp)["title"] is None

    # Promote back to titled card via JSON
    to_full_resp = client.put(
        f"/api/cards/{card_id}",
        json={"title": "Clue #1"},
        headers=_auth(token),
    )
    assert to_full_resp.status_code == 200
    assert _json(to_full_resp)["title"] == "Clue #1"

    # Convert to image-only via JSON title: null
    to_photo_json = client.put(
        f"/api/cards/{card_id}",
        json={"title": None},
        headers=_auth(token),
    )
    assert to_photo_json.status_code == 200
    assert _json(to_photo_json)["title"] is None


def test_removing_image_from_image_only_card_without_title_rejected(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    create_resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"image": (io.BytesIO(VALID_PNG), "solo.png")},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert create_resp.status_code == 201
    card = _json(create_resp)
    card_id = cast("int", card["id"])
    image_path = cast("str", card["image_path"])
    stored_file = upload_dir / image_path.removeprefix("/static/uploads/")
    assert stored_file.is_file()

    # JSON remove_image rejected
    r_json = client.put(
        f"/api/cards/{card_id}",
        json={"remove_image": True},
        headers=_auth(token),
    )
    assert r_json.status_code == 400
    assert _json(r_json) == {"error": "Title is required"}
    assert stored_file.is_file()

    # Multipart remove_image with empty title rejected
    r_mp = client.put(
        f"/api/cards/{card_id}",
        data={"title": "", "remove_image": "true"},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert r_mp.status_code == 400
    assert _json(r_mp) == {"error": "Title is required"}
    assert stored_file.is_file()


def test_connections_and_share_support_image_only_cards(
    client: FlaskClient, upload_dir: Path
) -> None:
    token = _register(client)
    board_id = _create_board(client, token)

    p1 = _json(
        client.post(
            f"/api/boards/{board_id}/cards",
            data={"image": (io.BytesIO(VALID_PNG), "p1.png")},
            content_type="multipart/form-data",
            headers=_auth(token),
        )
    )
    p2 = _json(
        client.post(
            f"/api/boards/{board_id}/cards",
            data={"image": (io.BytesIO(VALID_JPEG), "p2.jpg")},
            content_type="multipart/form-data",
            headers=_auth(token),
        )
    )
    titled = _json(
        client.post(
            f"/api/boards/{board_id}/cards",
            json={"title": "Suspect"},
            headers=_auth(token),
        )
    )

    c1 = client.post(
        "/api/connections",
        json={"card_id_1": p1["id"], "card_id_2": p2["id"]},
        headers=_auth(token),
    )
    assert c1.status_code == 201

    c2 = client.post(
        "/api/connections",
        json={"card_id_1": p1["id"], "card_id_2": titled["id"]},
        headers=_auth(token),
    )
    assert c2.status_code == 201

    share_resp = client.post(f"/api/boards/{board_id}/share", headers=_auth(token))
    assert share_resp.status_code in (200, 201)
    share_token = cast("str", _json(share_resp)["share_token"])

    shared_payload = _json(client.get(f"/api/share/{share_token}"))
    shared_cards = cast("list[dict[str, object]]", shared_payload["cards"])
    photo_cards = [c for c in shared_cards if c["title"] is None]
    assert len(photo_cards) == 2
