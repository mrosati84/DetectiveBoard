"""Tests for per-user and per-board resource quotas."""

import io
import uuid
from pathlib import Path
from typing import cast

import pytest
from flask.testing import FlaskClient

from app import app
from detectiveboard.config import parse_positive_int
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

VALID_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR-fake-png-payload"


def _auth(token: str) -> dict[str, str]:
    return auth_cookie_header(token)


def _register(client: FlaskClient, prefix: str = "quota") -> tuple[str, str]:
    username = f"{prefix}_{uuid.uuid4().hex[:10]}"
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = cast("dict[str, object]", resp.get_json())
    user = cast("dict[str, object]", body["user"])
    return extract_auth_cookie(resp), cast("str", user["username"])


# --------------------------------------------------------------------------- #
# Config parsing
# --------------------------------------------------------------------------- #


def test_parse_positive_int_defaults_and_valid_values() -> None:
    assert parse_positive_int(None, name="LIMIT", default=50) == 50
    assert parse_positive_int("", name="LIMIT", default=50) == 50
    assert parse_positive_int("  ", name="LIMIT", default=50) == 50
    assert parse_positive_int("1", name="LIMIT", default=50) == 1
    assert parse_positive_int(" 250 ", name="LIMIT", default=50) == 250


@pytest.mark.parametrize("raw", ["0", "-1", "-100", "abc", "1.5"])
def test_parse_positive_int_rejects_invalid_values(raw: str) -> None:
    with pytest.raises(ValueError, match="LIMIT must be a positive integer"):
        parse_positive_int(raw, name="LIMIT", default=50)


# --------------------------------------------------------------------------- #
# Per-user board quota
# --------------------------------------------------------------------------- #


def test_board_quota_enforced_per_user(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "MAX_BOARDS_PER_USER", 2)

    token_a, _ = _register(client, "usera")
    token_b, username_b = _register(client, "userb")

    r1 = client.post("/api/boards", json={"name": "B1"}, headers=_auth(token_a))
    assert r1.status_code == 201
    board1_id = cast("int", r1.get_json()["id"])

    r2 = client.post("/api/boards", json={"name": "B2"}, headers=_auth(token_a))
    assert r2.status_code == 201

    # Third board for user A is rejected.
    r3 = client.post("/api/boards", json={"name": "B3"}, headers=_auth(token_a))
    assert r3.status_code == 400
    assert r3.get_json() == {
        "error": "Board limit reached (max 2 boards per user)"
    }

    # Collaborating on user A's board does not consume user B's quota.
    collab_resp = client.post(
        f"/api/boards/{board1_id}/collaborators",
        json={"username": username_b},
        headers=_auth(token_a),
    )
    assert collab_resp.status_code == 201

    # User B can still create 2 own boards.
    assert (
        client.post(
            "/api/boards", json={"name": "B_1"}, headers=_auth(token_b)
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/boards", json={"name": "B_2"}, headers=_auth(token_b)
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/boards", json={"name": "B_3"}, headers=_auth(token_b)
        ).status_code
        == 400
    )

    # Deleting a board frees a slot for user A.
    del_resp = client.delete(f"/api/boards/{board1_id}", headers=_auth(token_a))
    assert del_resp.status_code == 200
    r4 = client.post("/api/boards", json={"name": "B4"}, headers=_auth(token_a))
    assert r4.status_code == 201


# --------------------------------------------------------------------------- #
# Per-board card quota (JSON & multipart + orphan upload cleanup)
# --------------------------------------------------------------------------- #


def test_card_quota_enforced_per_board_and_cleans_up_upload(
    client: FlaskClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setitem(app.config, "UPLOAD_FOLDER", str(uploads))
    monkeypatch.setitem(app.config, "MAX_CARDS_PER_BOARD", 2)

    token, _ = _register(client)
    board1 = cast(
        "int",
        client.post(
            "/api/boards", json={"name": "B1"}, headers=_auth(token)
        ).get_json()["id"],
    )
    board2 = cast(
        "int",
        client.post(
            "/api/boards", json={"name": "B2"}, headers=_auth(token)
        ).get_json()["id"],
    )

    c1 = client.post(
        f"/api/boards/{board1}/cards",
        json={"title": "C1"},
        headers=_auth(token),
    )
    assert c1.status_code == 201
    card1_id = cast("int", c1.get_json()["id"])

    c2 = client.post(
        f"/api/boards/{board1}/cards",
        data={"title": "C2"},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert c2.status_code == 201

    # Third card via JSON is rejected.
    c3_json = client.post(
        f"/api/boards/{board1}/cards",
        json={"title": "C3"},
        headers=_auth(token),
    )
    assert c3_json.status_code == 400
    assert c3_json.get_json() == {
        "error": "Card limit reached (max 2 cards per board)"
    }

    # Third card via multipart with an image is rejected and leaves no orphan file.
    c3_mp = client.post(
        f"/api/boards/{board1}/cards",
        data={
            "title": "C3",
            "image": (io.BytesIO(VALID_PNG), "clue.png"),
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert c3_mp.status_code == 400
    assert c3_mp.get_json() == {
        "error": "Card limit reached (max 2 cards per board)"
    }
    assert list(uploads.iterdir()) == []

    # Another board still has its own independent card quota.
    assert (
        client.post(
            f"/api/boards/{board2}/cards",
            json={"title": "Other board card"},
            headers=_auth(token),
        ).status_code
        == 201
    )

    # Deleting a card on board1 frees a slot.
    assert (
        client.delete(f"/api/cards/{card1_id}", headers=_auth(token)).status_code == 200
    )
    assert (
        client.post(
            f"/api/boards/{board1}/cards",
            json={"title": "C4"},
            headers=_auth(token),
        ).status_code
        == 201
    )


# --------------------------------------------------------------------------- #
# Per-board note quota
# --------------------------------------------------------------------------- #


def test_note_quota_enforced_per_board(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "MAX_NOTES_PER_BOARD", 2)

    token, _ = _register(client)
    board1 = cast(
        "int",
        client.post(
            "/api/boards", json={"name": "B1"}, headers=_auth(token)
        ).get_json()["id"],
    )
    board2 = cast(
        "int",
        client.post(
            "/api/boards", json={"name": "B2"}, headers=_auth(token)
        ).get_json()["id"],
    )

    n1 = client.post(
        f"/api/boards/{board1}/notes",
        json={"content": "N1"},
        headers=_auth(token),
    )
    assert n1.status_code == 201
    note1_id = cast("int", n1.get_json()["id"])

    n2 = client.post(
        f"/api/boards/{board1}/notes",
        json={"content": "N2"},
        headers=_auth(token),
    )
    assert n2.status_code == 201

    n3 = client.post(
        f"/api/boards/{board1}/notes",
        json={"content": "N3"},
        headers=_auth(token),
    )
    assert n3.status_code == 400
    assert n3.get_json() == {
        "error": "Note limit reached (max 2 notes per board)"
    }

    # Board 2 has its own independent note quota.
    assert (
        client.post(
            f"/api/boards/{board2}/notes",
            json={"content": "Other board note"},
            headers=_auth(token),
        ).status_code
        == 201
    )

    # Deleting a note frees a slot on board 1.
    assert (
        client.delete(f"/api/notes/{note1_id}", headers=_auth(token)).status_code == 200
    )
    assert (
        client.post(
            f"/api/boards/{board1}/notes",
            json={"content": "N4"},
            headers=_auth(token),
        ).status_code
        == 201
    )
