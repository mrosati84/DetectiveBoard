"""Tests for Slice 2: Shared Board Access, Permissions & Leave endpoint."""

from __future__ import annotations

import io
import uuid
from typing import cast

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from detectiveboard.database import db_session
from detectiveboard.db import (
    board_belongs_to_user,
    card_accessible_by_user,
    card_belongs_to_user,
    note_accessible_by_user,
    note_belongs_to_user,
    user_can_access_board,
)
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

PASSWORD = "password123"


def _unique_username(prefix: str = "user") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _json(resp: TestResponse) -> dict[str, object]:
    body = cast("dict[str, object] | None", resp.get_json())
    assert body is not None, f"expected JSON body, got: {resp.get_data(as_text=True)}"
    return body


def _auth(token: str) -> dict[str, str]:
    return auth_cookie_header(token)


def _register(
    client: FlaskClient, username: str | None = None
) -> tuple[str, str, int]:
    if username is None:
        username = _unique_username()
    resp = client.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD}
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = _json(resp)
    user = cast("dict[str, object]", body["user"])
    token = extract_auth_cookie(resp)
    return token, cast("str", user["username"]), cast("int", user["id"])


def _create_board(client: FlaskClient, token: str, name: str = "Case Board") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_auth(token))
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return cast("int", _json(resp)["id"])


def _add_collaborator(
    client: FlaskClient, owner_token: str, board_id: int, username: str
) -> None:
    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [username]},
        headers=_auth(owner_token),
    )
    assert resp.status_code in (200, 201), resp.get_data(as_text=True)


def _create_card(
    client: FlaskClient, token: str, board_id: int, title: str = "Clue"
) -> int:
    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": title},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return cast("int", _json(resp)["id"])


def _create_note(
    client: FlaskClient, token: str, board_id: int, content: str = "Lead"
) -> int:
    resp = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": content},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return cast("int", _json(resp)["id"])


# --------------------------------------------------------------------------- #
# DB helpers: owner-only vs collaborative access
# --------------------------------------------------------------------------- #


def test_db_access_helpers_distinguish_owner_collaborator_outsider(
    client: FlaskClient,
) -> None:
    owner_token, _, owner_id = _register(client, _unique_username("owner"))
    _, collab_name, collab_id = _register(client, _unique_username("collab"))
    _, _, outsider_id = _register(client, _unique_username("outsider"))

    board_id = _create_board(client, owner_token)
    card_id = _create_card(client, owner_token, board_id)
    note_id = _create_note(client, owner_token, board_id)
    _add_collaborator(client, owner_token, board_id, collab_name)

    with db_session() as session:
        # Owner has both ownership and access
        assert board_belongs_to_user(session, board_id, owner_id) is True
        assert user_can_access_board(session, board_id, owner_id) is True
        assert card_belongs_to_user(session, card_id, owner_id) is True
        assert card_accessible_by_user(session, card_id, owner_id) is True
        assert note_belongs_to_user(session, note_id, owner_id) is True
        assert note_accessible_by_user(session, note_id, owner_id) is True

        # Collaborator has access but NOT ownership
        assert board_belongs_to_user(session, board_id, collab_id) is False
        assert user_can_access_board(session, board_id, collab_id) is True
        assert card_belongs_to_user(session, card_id, collab_id) is False
        assert card_accessible_by_user(session, card_id, collab_id) is True
        assert note_belongs_to_user(session, note_id, collab_id) is False
        assert note_accessible_by_user(session, note_id, collab_id) is True

        # Outsider has neither
        assert board_belongs_to_user(session, board_id, outsider_id) is False
        assert user_can_access_board(session, board_id, outsider_id) is False
        assert card_belongs_to_user(session, card_id, outsider_id) is False
        assert card_accessible_by_user(session, card_id, outsider_id) is False
        assert note_belongs_to_user(session, note_id, outsider_id) is False
        assert note_accessible_by_user(session, note_id, outsider_id) is False


# --------------------------------------------------------------------------- #
# GET /api/boards & GET /api/boards/<id>
# --------------------------------------------------------------------------- #


def test_list_boards_includes_owned_and_shared_metadata(client: FlaskClient) -> None:
    owner_token, owner_name, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, collab_id = _register(client, _unique_username("collab"))
    outsider_token, _, _ = _register(client, _unique_username("outsider"))

    shared_board_id = _create_board(client, owner_token, "Shared Case")
    solo_board_id = _create_board(client, owner_token, "Solo Case")
    collab_own_board_id = _create_board(client, collab_token, "Collab Own")

    _add_collaborator(client, owner_token, shared_board_id, collab_name)

    # Owner sees both owned boards with accurate collaborators_count
    owner_resp = client.get("/api/boards", headers=_auth(owner_token))
    assert owner_resp.status_code == 200
    owner_boards = cast("list[dict[str, object]]", owner_resp.get_json())
    by_id = {cast("int", b["id"]): b for b in owner_boards}
    assert set(by_id) == {shared_board_id, solo_board_id}
    assert by_id[shared_board_id]["is_owner"] is True
    assert by_id[shared_board_id]["owner_username"] == owner_name
    assert by_id[shared_board_id]["collaborators_count"] == 1
    assert by_id[solo_board_id]["is_owner"] is True
    assert by_id[solo_board_id]["owner_username"] == owner_name
    assert by_id[solo_board_id]["collaborators_count"] == 0

    # Collaborator sees own board + shared board with is_owner=False
    collab_resp = client.get("/api/boards", headers=_auth(collab_token))
    assert collab_resp.status_code == 200
    collab_boards = cast("list[dict[str, object]]", collab_resp.get_json())
    c_by_id = {cast("int", b["id"]): b for b in collab_boards}
    assert set(c_by_id) == {collab_own_board_id, shared_board_id}
    assert c_by_id[collab_own_board_id]["is_owner"] is True
    assert c_by_id[collab_own_board_id]["owner_username"] == collab_name
    assert c_by_id[shared_board_id]["is_owner"] is False
    assert c_by_id[shared_board_id]["owner_username"] == owner_name
    assert c_by_id[shared_board_id]["collaborators_count"] == 1

    # Outsider sees neither
    outsider_resp = client.get("/api/boards", headers=_auth(outsider_token))
    assert outsider_resp.status_code == 200
    assert outsider_resp.get_json() == []

    # Revoking collaborator removes shared board from collaborator's list
    revoke = client.delete(
        f"/api/boards/{shared_board_id}/collaborators/{collab_id}",
        headers=_auth(owner_token),
    )
    assert revoke.status_code == 200
    collab_after = cast(
        "list[dict[str, object]]",
        client.get("/api/boards", headers=_auth(collab_token)).get_json(),
    )
    assert {cast("int", b["id"]) for b in collab_after} == {collab_own_board_id}


def test_get_board_hides_share_token_for_collaborator(client: FlaskClient) -> None:
    owner_token, owner_name, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, _ = _register(client, _unique_username("collab"))
    outsider_token, _, _ = _register(client, _unique_username("outsider"))

    board_id = _create_board(client, owner_token, "Secret Board")
    _add_collaborator(client, owner_token, board_id, collab_name)

    # Enable public share link as owner
    share_resp = client.post(
        f"/api/boards/{board_id}/share", headers=_auth(owner_token)
    )
    assert share_resp.status_code == 200
    share_token = cast("str", _json(share_resp)["share_token"])

    # Owner gets share_token + is_owner=True
    owner_get = client.get(f"/api/boards/{board_id}", headers=_auth(owner_token))
    assert owner_get.status_code == 200
    owner_board = cast("dict[str, object]", _json(owner_get)["board"])
    assert owner_board["is_owner"] is True
    assert owner_board["owner_username"] == owner_name
    assert owner_board["collaborators_count"] == 1
    assert owner_board["share_token"] == share_token

    # Collaborator gets board contents & metadata, but NO share_token
    collab_get = client.get(f"/api/boards/{board_id}", headers=_auth(collab_token))
    assert collab_get.status_code == 200
    collab_board = cast("dict[str, object]", _json(collab_get)["board"])
    assert collab_board["is_owner"] is False
    assert collab_board["owner_username"] == owner_name
    assert collab_board["collaborators_count"] == 1
    assert "share_token" not in collab_board

    # Outsider gets 404
    outsider_get = client.get(f"/api/boards/{board_id}", headers=_auth(outsider_token))
    assert outsider_get.status_code == 404


# --------------------------------------------------------------------------- #
# Cards, Notes, Connections CRUD for Collaborator vs Outsider
# --------------------------------------------------------------------------- #


def test_collaborator_cards_crud_and_outsider_denied(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, _ = _register(client, _unique_username("collab"))
    outsider_token, _, _ = _register(client, _unique_username("outsider"))

    board_id = _create_board(client, owner_token)
    _add_collaborator(client, owner_token, board_id, collab_name)

    # Collaborator creates card (including multipart image upload)
    create_resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "Collab Card",
            "description": "Found a clue",
            "pos_x": "120",
            "pos_y": "240",
            "image": (io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "clue.png"),
        },
        content_type="multipart/form-data",
        headers=_auth(collab_token),
    )
    assert create_resp.status_code == 201
    card_id = cast("int", _json(create_resp)["id"])
    assert _json(create_resp)["image_path"] is not None

    # Collaborator moves card via JSON PUT
    move_resp = client.put(
        f"/api/cards/{card_id}",
        json={"pos_x": 350.0, "pos_y": 420.0},
        headers=_auth(collab_token),
    )
    assert move_resp.status_code == 200
    assert _json(move_resp)["pos_x"] == 350.0

    # Collaborator edits card via multipart PUT
    edit_resp = client.put(
        f"/api/cards/{card_id}",
        data={"title": "Updated Clue", "description": "Verified", "color": "#f5e6c8"},
        content_type="multipart/form-data",
        headers=_auth(collab_token),
    )
    assert edit_resp.status_code == 200
    assert _json(edit_resp)["title"] == "Updated Clue"

    # Outsider denied on create, update, delete
    assert (
        client.post(
            f"/api/boards/{board_id}/cards",
            data={"title": "Intruder"},
            content_type="multipart/form-data",
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/cards/{card_id}",
            json={"pos_x": 0},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/cards/{card_id}", headers=_auth(outsider_token)
        ).status_code
        == 404
    )

    # Collaborator deletes card
    del_resp = client.delete(f"/api/cards/{card_id}", headers=_auth(collab_token))
    assert del_resp.status_code == 200
    assert _json(del_resp) == {"success": True}


def test_collaborator_notes_crud_and_outsider_denied(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, _ = _register(client, _unique_username("collab"))
    outsider_token, _, _ = _register(client, _unique_username("outsider"))

    board_id = _create_board(client, owner_token)
    _add_collaborator(client, owner_token, board_id, collab_name)

    # Collaborator creates note
    create_resp = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": "Check alibi", "pos_x": 50, "pos_y": 75},
        headers=_auth(collab_token),
    )
    assert create_resp.status_code == 201
    note_id = cast("int", _json(create_resp)["id"])

    # Collaborator updates note
    update_resp = client.put(
        f"/api/notes/{note_id}",
        json={"content": "Alibi confirmed", "pos_x": 99},
        headers=_auth(collab_token),
    )
    assert update_resp.status_code == 200
    assert _json(update_resp)["content"] == "Alibi confirmed"

    # Outsider denied on create, update, delete
    assert (
        client.post(
            f"/api/boards/{board_id}/notes",
            json={"content": "Hack"},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/notes/{note_id}",
            json={"content": "Hack"},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/notes/{note_id}", headers=_auth(outsider_token)
        ).status_code
        == 404
    )

    # Collaborator deletes note
    del_resp = client.delete(f"/api/notes/{note_id}", headers=_auth(collab_token))
    assert del_resp.status_code == 200
    assert _json(del_resp) == {"success": True}


def test_collaborator_connections_crud_and_outsider_denied(
    client: FlaskClient,
) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, _ = _register(client, _unique_username("collab"))
    outsider_token, _, _ = _register(client, _unique_username("outsider"))

    board_id = _create_board(client, owner_token)
    card_a = _create_card(client, owner_token, board_id, "Suspect A")
    card_b = _create_card(client, owner_token, board_id, "Suspect B")
    _add_collaborator(client, owner_token, board_id, collab_name)

    # Outsider cannot create connection
    assert (
        client.post(
            "/api/connections",
            json={"card_id_1": card_a, "card_id_2": card_b},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )

    # Collaborator creates connection
    create_resp = client.post(
        "/api/connections",
        json={"card_id_1": card_a, "card_id_2": card_b},
        headers=_auth(collab_token),
    )
    assert create_resp.status_code == 201

    # Outsider cannot delete connection
    assert (
        client.delete(
            "/api/connections",
            json={"card_id_1": card_a, "card_id_2": card_b},
            headers=_auth(outsider_token),
        ).status_code
        == 404
    )

    # Collaborator deletes connection
    del_resp = client.delete(
        "/api/connections",
        json={"card_id_1": card_a, "card_id_2": card_b},
        headers=_auth(collab_token),
    )
    assert del_resp.status_code == 200
    assert _json(del_resp) == {"success": True}


# --------------------------------------------------------------------------- #
# Owner-only endpoints denied for collaborator
# --------------------------------------------------------------------------- #


def test_collaborator_denied_owner_only_endpoints(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, collab_id = _register(client, _unique_username("collab"))
    _, other_name, _ = _register(client, _unique_username("other"))

    board_id = _create_board(client, owner_token, "Original Name")
    _add_collaborator(client, owner_token, board_id, collab_name)

    # Rename board -> 404
    rename_resp = client.patch(
        f"/api/boards/{board_id}",
        json={"name": "Hijacked"},
        headers=_auth(collab_token),
    )
    assert rename_resp.status_code == 404

    # Delete board -> 403 and board still exists
    delete_resp = client.delete(
        f"/api/boards/{board_id}", headers=_auth(collab_token)
    )
    assert delete_resp.status_code == 403
    owner_board = cast(
        "dict[str, object]",
        _json(client.get(f"/api/boards/{board_id}", headers=_auth(owner_token)))[
            "board"
        ],
    )
    assert owner_board["name"] == "Original Name"

    # Public share enable/disable -> 404
    assert (
        client.post(
            f"/api/boards/{board_id}/share", headers=_auth(collab_token)
        ).status_code
        == 404
    )
    share_token = cast(
        "str",
        _json(client.post(f"/api/boards/{board_id}/share", headers=_auth(owner_token)))[
            "share_token"
        ],
    )
    assert (
        client.delete(
            f"/api/boards/{board_id}/share", headers=_auth(collab_token)
        ).status_code
        == 404
    )
    assert client.get(f"/api/share/{share_token}").status_code == 200

    # Collaborators management -> 404
    assert (
        client.get(
            f"/api/boards/{board_id}/collaborators", headers=_auth(collab_token)
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/boards/{board_id}/collaborators",
            json={"usernames": [other_name]},
            headers=_auth(collab_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/boards/{board_id}/collaborators/{collab_id}",
            headers=_auth(collab_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/boards/{board_id}/collaborators",
            json={"user_ids": [collab_id]},
            headers=_auth(collab_token),
        ).status_code
        == 404
    )


# --------------------------------------------------------------------------- #
# POST /api/boards/<id>/leave
# --------------------------------------------------------------------------- #


def test_leave_board_lifecycle_and_validations(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, _ = _register(client, _unique_username("collab"))
    outsider_token, _, _ = _register(client, _unique_username("outsider"))

    board_id = _create_board(client, owner_token, "Joint Investigation")
    card_id = _create_card(client, owner_token, board_id, "Evidence")
    _add_collaborator(client, owner_token, board_id, collab_name)

    # Unauthenticated -> 401
    assert client.post(f"/api/boards/{board_id}/leave").status_code == 401

    # Owner cannot leave own board -> 400
    owner_leave = client.post(
        f"/api/boards/{board_id}/leave", headers=_auth(owner_token)
    )
    assert owner_leave.status_code == 400

    # Outsider cannot leave -> 404
    outsider_leave = client.post(
        f"/api/boards/{board_id}/leave", headers=_auth(outsider_token)
    )
    assert outsider_leave.status_code == 404

    # Collaborator leaves -> 200
    leave_resp = client.post(
        f"/api/boards/{board_id}/leave", headers=_auth(collab_token)
    )
    assert leave_resp.status_code == 200
    assert _json(leave_resp) == {"success": True}

    # Collaborator immediately loses all access
    assert (
        client.get(f"/api/boards/{board_id}", headers=_auth(collab_token)).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/cards/{card_id}",
            json={"pos_x": 10},
            headers=_auth(collab_token),
        ).status_code
        == 404
    )
    assert client.get("/api/boards", headers=_auth(collab_token)).get_json() == []

    # Leaving again -> 404
    assert (
        client.post(
            f"/api/boards/{board_id}/leave", headers=_auth(collab_token)
        ).status_code
        == 404
    )

    # Owner still owns board and collaborators_count is back to 0
    owner_get = client.get(f"/api/boards/{board_id}", headers=_auth(owner_token))
    assert owner_get.status_code == 200
    owner_board = cast("dict[str, object]", _json(owner_get)["board"])
    assert owner_board["collaborators_count"] == 0
