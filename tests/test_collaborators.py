"""Tests for Slice 1: Board Collaborator Management (share by username & revoke)."""

from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path
from typing import cast

from flask.testing import FlaskClient
from sqlalchemy import inspect
from werkzeug.test import TestResponse

from detectiveboard.database import get_engine
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEST_DATABASE = "detectiveboard_test"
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


# --------------------------------------------------------------------------- #
# Schema & Migration
# --------------------------------------------------------------------------- #


def test_board_collaborators_indexes_and_migration_round_trip() -> None:
    env = {**os.environ, "DATABASE_NAME": TEST_DATABASE}

    inspector = inspect(get_engine())
    index_names = {idx["name"] for idx in inspector.get_indexes("board_collaborators")}
    assert "ix_board_collaborators_board_id" in index_names
    assert "ix_board_collaborators_user_id" in index_names

    # Verify downgrade cleanly drops the table and upgrade recreates it.
    try:
        subprocess.run(
            ["uv", "run", "alembic", "downgrade", "007"],
            cwd=PROJECT_ROOT,
            env=env,
            check=True,
            capture_output=True,
        )
        get_engine().dispose()
        assert not inspect(get_engine()).has_table("board_collaborators")
    finally:
        subprocess.run(
            ["uv", "run", "alembic", "upgrade", "head"],
            cwd=PROJECT_ROOT,
            env=env,
            check=True,
            capture_output=True,
        )
        get_engine().dispose()

    assert inspect(get_engine()).has_table("board_collaborators")


# --------------------------------------------------------------------------- #
# CRUD: List, Add (single & multiple), Revoke (single & multiple)
# --------------------------------------------------------------------------- #


def test_list_collaborators_empty(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    board_id = _create_board(client, owner_token)

    resp = client.get(
        f"/api/boards/{board_id}/collaborators", headers=_auth(owner_token)
    )
    assert resp.status_code == 200
    assert _json(resp) == {"collaborators": []}


def test_add_single_and_multiple_collaborators(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    _, alice_name, alice_id = _register(client, _unique_username("alice"))
    _, bob_name, bob_id = _register(client, _unique_username("bob"))
    _, carol_name, carol_id = _register(client, _unique_username("carol"))
    board_id = _create_board(client, owner_token)

    # Add single collaborator
    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name]},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 201
    body = _json(resp)
    assert body["added"] == [alice_name]
    collabs = cast("list[dict[str, object]]", body["collaborators"])
    assert len(collabs) == 1
    assert collabs[0]["user_id"] == alice_id
    assert collabs[0]["username"] == alice_name
    assert isinstance(collabs[0]["created_at"], str) and collabs[0]["created_at"]

    # Add multiple collaborators with mixed case, whitespace, and duplicates
    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [f"  {bob_name.upper()} ", carol_name, bob_name]},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 201
    body = _json(resp)
    assert body["added"] == [bob_name, carol_name]
    collabs = cast("list[dict[str, object]]", body["collaborators"])
    assert {c["user_id"] for c in collabs} == {alice_id, bob_id, carol_id}
    assert {c["username"] for c in collabs} == {alice_name, bob_name, carol_name}

    # GET returns all three
    get_resp = client.get(
        f"/api/boards/{board_id}/collaborators", headers=_auth(owner_token)
    )
    assert get_resp.status_code == 200
    get_collabs = cast("list[dict[str, object]]", _json(get_resp)["collaborators"])
    assert len(get_collabs) == 3


def test_add_collaborators_accepts_comma_separated_string(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    _, alice_name, _ = _register(client, _unique_username("alice"))
    _, bob_name, _ = _register(client, _unique_username("bob"))
    board_id = _create_board(client, owner_token)

    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": f" {alice_name} , {bob_name.upper()} "},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 201
    body = _json(resp)
    assert body["added"] == [alice_name, bob_name]


def test_add_collaborator_with_spaces_in_username(client: FlaskClient) -> None:
    from werkzeug.security import generate_password_hash

    from detectiveboard.database import db_session
    from detectiveboard.services import accounts

    owner_token, _, _ = _register(client, _unique_username("owner"))
    board_id = _create_board(client, owner_token)

    spaced_one = f"roni iron {uuid.uuid4().hex[:6]}"
    spaced_two = f"jane doe {uuid.uuid4().hex[:6]}"
    with db_session() as session:
        user_one = accounts.create_user(
            session, spaced_one, generate_password_hash(PASSWORD)
        )
        user_two = accounts.create_user(
            session, spaced_two, generate_password_hash(PASSWORD)
        )
        session.commit()

    # List payload with internal space and mixed case
    resp_list = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [f"  {spaced_one.upper()}  "]},
        headers=_auth(owner_token),
    )
    assert resp_list.status_code == 201, resp_list.get_data(as_text=True)
    body_list = _json(resp_list)
    assert body_list["added"] == [spaced_one]

    # Comma-separated string payload containing spaced usernames
    resp_str = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": f" {spaced_one} , {spaced_two.title()} "},
        headers=_auth(owner_token),
    )
    assert resp_str.status_code == 201, resp_str.get_data(as_text=True)
    body_str = _json(resp_str)
    assert body_str["added"] == [spaced_two]
    collabs = cast("list[dict[str, object]]", body_str["collaborators"])
    assert {c["user_id"] for c in collabs} == {user_one["id"], user_two["id"]}
    assert {c["username"] for c in collabs} == {spaced_one, spaced_two}


def test_add_duplicate_collaborator_is_idempotent(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    _, alice_name, _ = _register(client, _unique_username("alice"))
    _, bob_name, _ = _register(client, _unique_username("bob"))
    board_id = _create_board(client, owner_token)

    first = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name]},
        headers=_auth(owner_token),
    )
    assert first.status_code == 201

    # Re-adding alice alone succeeds idempotently with 200 and added=[]
    again = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name]},
        headers=_auth(owner_token),
    )
    assert again.status_code == 200
    body = _json(again)
    assert body["added"] == []
    assert len(cast("list[object]", body["collaborators"])) == 1

    # Adding alice (existing) + bob (new) adds only bob
    mixed = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name, bob_name]},
        headers=_auth(owner_token),
    )
    assert mixed.status_code == 201
    mixed_body = _json(mixed)
    assert mixed_body["added"] == [bob_name]
    assert len(cast("list[object]", mixed_body["collaborators"])) == 2


def test_revoke_single_collaborator(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    _, alice_name, alice_id = _register(client, _unique_username("alice"))
    _, bob_name, bob_id = _register(client, _unique_username("bob"))
    board_id = _create_board(client, owner_token)

    client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name, bob_name]},
        headers=_auth(owner_token),
    )

    resp = client.delete(
        f"/api/boards/{board_id}/collaborators/{alice_id}",
        headers=_auth(owner_token),
    )
    assert resp.status_code == 200
    body = _json(resp)
    assert body["removed"] == [alice_id]
    remaining = cast("list[dict[str, object]]", body["collaborators"])
    assert [c["user_id"] for c in remaining] == [bob_id]

    # Revoking an already-removed collaborator returns 404
    resp_again = client.delete(
        f"/api/boards/{board_id}/collaborators/{alice_id}",
        headers=_auth(owner_token),
    )
    assert resp_again.status_code == 404


def test_revoke_multiple_collaborators(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    _, alice_name, alice_id = _register(client, _unique_username("alice"))
    _, bob_name, bob_id = _register(client, _unique_username("bob"))
    _, carol_name, carol_id = _register(client, _unique_username("carol"))
    board_id = _create_board(client, owner_token)

    client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name, bob_name, carol_name]},
        headers=_auth(owner_token),
    )

    resp = client.delete(
        f"/api/boards/{board_id}/collaborators",
        json={"user_ids": [alice_id, carol_id]},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 200
    body = _json(resp)
    assert set(cast("list[int]", body["removed"])) == {alice_id, carol_id}
    remaining = cast("list[dict[str, object]]", body["collaborators"])
    assert [c["user_id"] for c in remaining] == [bob_id]


# --------------------------------------------------------------------------- #
# Validations
# --------------------------------------------------------------------------- #


def test_add_nonexistent_usernames_fails_atomically(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    _, alice_name, _ = _register(client, _unique_username("alice"))
    board_id = _create_board(client, owner_token)

    # Single missing username alongside a valid username -> nothing is added
    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name, "ghost_user"]},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 404
    body = _json(resp)
    assert "ghost_user" in cast("str", body["error"])
    assert body["missing"] == ["ghost_user"]

    # Multiple missing usernames
    resp_multi = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": ["ghost_one", "ghost_two"]},
        headers=_auth(owner_token),
    )
    assert resp_multi.status_code == 404
    body_multi = _json(resp_multi)
    assert body_multi["missing"] == ["ghost_one", "ghost_two"]
    assert "ghost_one" in cast("str", body_multi["error"])
    assert "ghost_two" in cast("str", body_multi["error"])

    # Confirm alice was NOT added when the batch failed
    list_resp = client.get(
        f"/api/boards/{board_id}/collaborators", headers=_auth(owner_token)
    )
    assert _json(list_resp) == {"collaborators": []}


def test_add_self_rejected(client: FlaskClient) -> None:
    owner_token, owner_name, _ = _register(client, _unique_username("owner"))
    _, alice_name, _ = _register(client, _unique_username("alice"))
    board_id = _create_board(client, owner_token)

    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name, owner_name.upper()]},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 400
    assert "yourself" in cast("str", _json(resp)["error"]).lower()

    # Confirm nobody was added
    list_resp = client.get(
        f"/api/boards/{board_id}/collaborators", headers=_auth(owner_token)
    )
    assert _json(list_resp) == {"collaborators": []}


def test_add_empty_and_invalid_inputs_rejected(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    board_id = _create_board(client, owner_token)

    for payload in [
        {},
        {"usernames": []},
        {"usernames": ["", "   "]},
        {"usernames": " , , "},
        {"usernames": [123]},
        {"usernames": None},
    ]:
        resp = client.post(
            f"/api/boards/{board_id}/collaborators",
            json=payload,
            headers=_auth(owner_token),
        )
        assert resp.status_code == 400, f"expected 400 for {payload}"


def test_bulk_revoke_invalid_inputs_rejected(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    board_id = _create_board(client, owner_token)

    for payload in [
        {},
        {"user_ids": []},
        {"user_ids": ["1"]},
        {"user_ids": [True]},
        {"user_ids": "1"},
    ]:
        resp = client.delete(
            f"/api/boards/{board_id}/collaborators",
            json=payload,
            headers=_auth(owner_token),
        )
        assert resp.status_code == 400, f"expected 400 for {payload}"


# --------------------------------------------------------------------------- #
# Auth & Ownership Checks
# --------------------------------------------------------------------------- #


def test_unauthenticated_requests_return_401(client: FlaskClient) -> None:
    assert client.get("/api/boards/1/collaborators").status_code == 401
    assert (
        client.post("/api/boards/1/collaborators", json={"usernames": ["a"]}).status_code
        == 401
    )
    assert client.delete("/api/boards/1/collaborators/2").status_code == 401
    assert (
        client.delete("/api/boards/1/collaborators", json={"user_ids": [2]}).status_code
        == 401
    )


def test_non_owner_cannot_manage_collaborators(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    collab_token, collab_name, collab_id = _register(client, _unique_username("collab"))
    other_token, other_name, _ = _register(client, _unique_username("other"))
    board_id = _create_board(client, owner_token)

    # Owner adds collab
    add_resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [collab_name]},
        headers=_auth(owner_token),
    )
    assert add_resp.status_code == 201

    # Neither an unrelated user nor a collaborator can list/add/revoke
    for token in (other_token, collab_token):
        assert (
            client.get(
                f"/api/boards/{board_id}/collaborators", headers=_auth(token)
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/boards/{board_id}/collaborators",
                json={"usernames": [other_name]},
                headers=_auth(token),
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/boards/{board_id}/collaborators/{collab_id}",
                headers=_auth(token),
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/boards/{board_id}/collaborators",
                json={"user_ids": [collab_id]},
                headers=_auth(token),
            ).status_code
            == 404
        )


# --------------------------------------------------------------------------- #
# Isolation from Public /share/<token> & Frontend Template Smoke Test
# --------------------------------------------------------------------------- #


def test_public_share_unaffected_by_collaborators(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    _, alice_name, alice_id = _register(client, _unique_username("alice"))
    board_id = _create_board(client, owner_token)

    # Enable public share
    share_resp = client.post(
        f"/api/boards/{board_id}/share", headers=_auth(owner_token)
    )
    assert share_resp.status_code == 200
    share_token = cast("str", _json(share_resp)["share_token"])

    # Add and revoke collaborator
    assert (
        client.post(
            f"/api/boards/{board_id}/collaborators",
            json={"usernames": [alice_name]},
            headers=_auth(owner_token),
        ).status_code
        == 201
    )
    assert (
        client.delete(
            f"/api/boards/{board_id}/collaborators/{alice_id}",
            headers=_auth(owner_token),
        ).status_code
        == 200
    )

    # Public share link still works untouched
    assert client.get(f"/share/{share_token}").status_code == 200
    api_share = client.get(f"/api/share/{share_token}")
    assert api_share.status_code == 200
    assert cast("dict[str, object]", _json(api_share)["board"])["id"] == board_id

    # Disabling public share does not wipe collaborators
    client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name]},
        headers=_auth(owner_token),
    )
    assert (
        client.delete(
            f"/api/boards/{board_id}/share", headers=_auth(owner_token)
        ).status_code
        == 200
    )
    list_resp = client.get(
        f"/api/boards/{board_id}/collaborators", headers=_auth(owner_token)
    )
    collabs = cast("list[dict[str, object]]", _json(list_resp)["collaborators"])
    assert len(collabs) == 1
    assert collabs[0]["user_id"] == alice_id


def test_board_page_renders_collaborate_ui(client: FlaskClient) -> None:
    resp = client.get("/board")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="collaborate-btn"' in html
    assert 'id="collaborators-modal-overlay"' in html
    assert 'id="collaborators-username-input"' in html
    assert 'id="collaborators-list"' in html
