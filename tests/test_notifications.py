"""Tests for Slice 3: In-App Notifications System (Bell, Badge & Dropdown)."""

from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path
from typing import cast

from flask.testing import FlaskClient
from sqlalchemy import inspect
from werkzeug.test import TestResponse

from detectiveboard.database import db_session, get_engine
from detectiveboard.services import notifications as notifications_service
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


def _create_board(client: FlaskClient, token: str, name: str = "Case 1") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_auth(token))
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return cast("int", _json(resp)["id"])


# --------------------------------------------------------------------------- #
# Schema & Migration
# --------------------------------------------------------------------------- #


def test_notifications_table_structure_and_migration_round_trip() -> None:
    env = {**os.environ, "DATABASE_NAME": TEST_DATABASE}

    inspector = inspect(get_engine())
    assert inspector.has_table("notifications")

    col_names = {col["name"] for col in inspector.get_columns("notifications")}
    assert col_names == {
        "id",
        "user_id",
        "type",
        "board_id",
        "board_name",
        "actor_username",
        "update_slug",
        "is_read",
        "created_at",
    }

    index_names = {idx["name"] for idx in inspector.get_indexes("notifications")}
    assert "ix_notifications_user_read_created" in index_names

    fks = {
        fk["constrained_columns"][0]: (
            fk["referred_table"],
            fk["referred_columns"][0],
            (fk.get("options") or {}).get("ondelete"),
        )
        for fk in inspector.get_foreign_keys("notifications")
    }
    assert fks["user_id"] == ("users", "id", "CASCADE")
    assert fks["board_id"] == ("boards", "id", "SET NULL")

    # Verify downgrade cleanly drops the table and upgrade recreates it.
    try:
        subprocess.run(
            ["uv", "run", "alembic", "downgrade", "008"],
            cwd=PROJECT_ROOT,
            env=env,
            check=True,
            capture_output=True,
        )
        get_engine().dispose()
        assert not inspect(get_engine()).has_table("notifications")
    finally:
        subprocess.run(
            ["uv", "run", "alembic", "upgrade", "head"],
            cwd=PROJECT_ROOT,
            env=env,
            check=True,
            capture_output=True,
        )
        get_engine().dispose()

    assert inspect(get_engine()).has_table("notifications")


# --------------------------------------------------------------------------- #
# Auth Guards
# --------------------------------------------------------------------------- #


def test_notifications_endpoints_require_auth(client: FlaskClient) -> None:
    assert client.get("/api/notifications").status_code == 401
    assert client.patch("/api/notifications/1/read").status_code == 401
    assert client.post("/api/notifications/read-all").status_code == 401


# --------------------------------------------------------------------------- #
# Collaboration Triggers
# --------------------------------------------------------------------------- #


def test_add_collaborator_creates_board_shared_notification_without_duplicates(
    client: FlaskClient,
) -> None:
    owner_token, owner_name, _ = _register(client, _unique_username("owner"))
    alice_token, alice_name, _ = _register(client, _unique_username("alice"))
    bob_token, bob_name, _ = _register(client, _unique_username("bob"))
    board_id = _create_board(client, owner_token, name="Red Thread Mystery")

    # Add Alice
    resp = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name]},
        headers=_auth(owner_token),
    )
    assert resp.status_code == 201

    alice_resp = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert alice_resp["unread_count"] == 1
    notifs = cast("list[dict[str, object]]", alice_resp["notifications"])
    assert len(notifs) == 1
    assert notifs[0]["type"] == "board_shared"
    assert notifs[0]["board_id"] == board_id
    assert notifs[0]["board_name"] == "Red Thread Mystery"
    assert notifs[0]["actor_username"] == owner_name
    assert notifs[0]["is_read"] is False
    assert isinstance(notifs[0]["id"], int)
    assert isinstance(notifs[0]["created_at"], str) and notifs[0]["created_at"]

    # Re-invite Alice alongside new collaborator Bob:
    # Alice must NOT get a duplicate notification; Bob gets exactly one.
    resp2 = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name, bob_name]},
        headers=_auth(owner_token),
    )
    assert resp2.status_code == 201

    alice_resp2 = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert alice_resp2["unread_count"] == 1
    assert len(cast("list[object]", alice_resp2["notifications"])) == 1

    bob_resp = _json(client.get("/api/notifications", headers=_auth(bob_token)))
    assert bob_resp["unread_count"] == 1
    bob_notifs = cast("list[dict[str, object]]", bob_resp["notifications"])
    assert len(bob_notifs) == 1
    assert bob_notifs[0]["type"] == "board_shared"
    assert bob_notifs[0]["board_id"] == board_id
    assert bob_notifs[0]["actor_username"] == owner_name

    # Pure duplicate invite produces no new notifications
    resp3 = client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"usernames": [alice_name]},
        headers=_auth(owner_token),
    )
    assert resp3.status_code == 200
    alice_resp3 = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert alice_resp3["unread_count"] == 1


def test_revoke_single_and_bulk_creates_access_revoked_notifications(
    client: FlaskClient,
) -> None:
    owner_token, owner_name, _ = _register(client, _unique_username("owner"))
    alice_token, alice_name, alice_id = _register(client, _unique_username("alice"))
    bob_token, bob_name, bob_id = _register(client, _unique_username("bob"))
    carol_token, carol_name, carol_id = _register(client, _unique_username("carol"))
    dave_token, _, dave_id = _register(client, _unique_username("dave"))
    board_id = _create_board(client, owner_token, name="Cold Case")

    assert (
        client.post(
            f"/api/boards/{board_id}/collaborators",
            json={"usernames": [alice_name, bob_name, carol_name]},
            headers=_auth(owner_token),
        ).status_code
        == 201
    )

    # Single revoke Alice
    assert (
        client.delete(
            f"/api/boards/{board_id}/collaborators/{alice_id}",
            headers=_auth(owner_token),
        ).status_code
        == 200
    )

    alice_body = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert alice_body["unread_count"] == 2
    alice_notifs = cast("list[dict[str, object]]", alice_body["notifications"])
    assert alice_notifs[0]["type"] == "access_revoked"
    assert alice_notifs[0]["board_id"] == board_id
    assert alice_notifs[0]["board_name"] == "Cold Case"
    assert alice_notifs[0]["actor_username"] == owner_name
    assert alice_notifs[1]["type"] == "board_shared"

    # Bulk revoke Bob, Carol, and Dave (Dave was never a collaborator)
    assert (
        client.delete(
            f"/api/boards/{board_id}/collaborators",
            json={"user_ids": [bob_id, carol_id, dave_id]},
            headers=_auth(owner_token),
        ).status_code
        == 200
    )

    for token in (bob_token, carol_token):
        body = _json(client.get("/api/notifications", headers=_auth(token)))
        assert body["unread_count"] == 2
        items = cast("list[dict[str, object]]", body["notifications"])
        assert items[0]["type"] == "access_revoked"
        assert items[0]["board_name"] == "Cold Case"
        assert items[0]["actor_username"] == owner_name

    # Dave was not a collaborator, so Dave gets 0 notifications
    dave_body = _json(client.get("/api/notifications", headers=_auth(dave_token)))
    assert dave_body["unread_count"] == 0
    assert dave_body["notifications"] == []


def test_leave_board_creates_collaborator_left_notification_for_owner(
    client: FlaskClient,
) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    alice_token, alice_name, _ = _register(client, _unique_username("alice"))
    board_id = _create_board(client, owner_token, name="Harbor Leads")

    assert (
        client.post(
            f"/api/boards/{board_id}/collaborators",
            json={"usernames": [alice_name]},
            headers=_auth(owner_token),
        ).status_code
        == 201
    )

    leave_resp = client.post(
        f"/api/boards/{board_id}/leave", headers=_auth(alice_token)
    )
    assert leave_resp.status_code == 200

    owner_body = _json(client.get("/api/notifications", headers=_auth(owner_token)))
    assert owner_body["unread_count"] == 1
    items = cast("list[dict[str, object]]", owner_body["notifications"])
    assert len(items) == 1
    assert items[0]["type"] == "collaborator_left"
    assert items[0]["board_id"] == board_id
    assert items[0]["board_name"] == "Harbor Leads"
    assert items[0]["actor_username"] == alice_name
    assert items[0]["is_read"] is False


# --------------------------------------------------------------------------- #
# Listing, Ordering, Limit, Mark Read & Isolation
# --------------------------------------------------------------------------- #


def test_list_notifications_ordering_limit_and_unread_count(
    client: FlaskClient,
) -> None:
    token, _, user_id = _register(client, _unique_username("recipient"))

    with db_session() as session:
        created_ids: list[int] = []
        for idx in range(35):
            notif = notifications_service.create_notification(
                session,
                user_id=user_id,
                type=notifications_service.NOTIFICATION_TYPE_BOARD_SHARED,
                board_id=None,
                board_name=f"Board {idx}",
                actor_username="alice",
            )
            created_ids.append(cast("int", notif["id"]))
        session.commit()

    body = _json(client.get("/api/notifications", headers=_auth(token)))
    items = cast("list[dict[str, object]]", body["notifications"])
    assert len(items) == 30
    assert body["unread_count"] == 35
    # Ordered newest first (created_at DESC, id DESC)
    returned_ids = [cast("int", item["id"]) for item in items]
    assert returned_ids == list(reversed(created_ids))[:30]


def test_mark_single_and_all_read_and_user_isolation(client: FlaskClient) -> None:
    owner_token, _, _ = _register(client, _unique_username("owner"))
    alice_token, alice_name, _ = _register(client, _unique_username("alice"))
    bob_token, bob_name, _ = _register(client, _unique_username("bob"))

    board_1 = _create_board(client, owner_token, name="Case A")
    board_2 = _create_board(client, owner_token, name="Case B")

    assert (
        client.post(
            f"/api/boards/{board_1}/collaborators",
            json={"usernames": [alice_name, bob_name]},
            headers=_auth(owner_token),
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/boards/{board_2}/collaborators",
            json={"usernames": [alice_name]},
            headers=_auth(owner_token),
        ).status_code
        == 201
    )

    alice_body = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert alice_body["unread_count"] == 2
    alice_items = cast("list[dict[str, object]]", alice_body["notifications"])
    first_id = cast("int", alice_items[0]["id"])

    # Bob cannot mark Alice's notification as read (404)
    forbidden_patch = client.patch(
        f"/api/notifications/{first_id}/read", headers=_auth(bob_token)
    )
    assert forbidden_patch.status_code == 404

    # Non-existent notification id returns 404
    missing_patch = client.patch(
        "/api/notifications/999999/read", headers=_auth(alice_token)
    )
    assert missing_patch.status_code == 404

    # Alice marks her first notification as read
    patch_resp = client.patch(
        f"/api/notifications/{first_id}/read", headers=_auth(alice_token)
    )
    assert patch_resp.status_code == 200
    patched_notif = cast("dict[str, object]", _json(patch_resp)["notification"])
    assert patched_notif["id"] == first_id
    assert patched_notif["is_read"] is True

    alice_after_one = _json(
        client.get("/api/notifications", headers=_auth(alice_token))
    )
    assert alice_after_one["unread_count"] == 1

    # Bob's read-all does NOT affect Alice's remaining unread notification
    bob_read_all = client.post("/api/notifications/read-all", headers=_auth(bob_token))
    assert bob_read_all.status_code == 200
    assert _json(bob_read_all)["updated"] == 1

    bob_after = _json(client.get("/api/notifications", headers=_auth(bob_token)))
    assert bob_after["unread_count"] == 0

    alice_still = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert alice_still["unread_count"] == 1

    # Alice marks all as read
    alice_read_all = client.post(
        "/api/notifications/read-all", headers=_auth(alice_token)
    )
    assert alice_read_all.status_code == 200
    assert _json(alice_read_all)["updated"] == 1

    alice_done = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert alice_done["unread_count"] == 0
    assert all(
        item["is_read"] is True
        for item in cast("list[dict[str, object]]", alice_done["notifications"])
    )


def test_board_deletion_preserves_notification_with_null_board_id(
    client: FlaskClient,
) -> None:
    owner_token, owner_name, _ = _register(client, _unique_username("owner"))
    alice_token, alice_name, _ = _register(client, _unique_username("alice"))
    board_id = _create_board(client, owner_token, name="Ephemeral Case")

    assert (
        client.post(
            f"/api/boards/{board_id}/collaborators",
            json={"usernames": [alice_name]},
            headers=_auth(owner_token),
        ).status_code
        == 201
    )

    # Owner deletes the board
    del_resp = client.delete(f"/api/boards/{board_id}", headers=_auth(owner_token))
    assert del_resp.status_code == 200

    # Alice's notification still exists with board_id = None and intact board_name
    body = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert body["unread_count"] == 1
    items = cast("list[dict[str, object]]", body["notifications"])
    assert len(items) == 1
    assert items[0]["board_id"] is None
    assert items[0]["board_name"] == "Ephemeral Case"
    assert items[0]["actor_username"] == owner_name
    assert items[0]["type"] == "board_shared"


def test_board_page_renders_notifications_bell_and_dropdown(
    client: FlaskClient,
) -> None:
    resp = client.get("/board")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="notifications-wrapper"' in html
    assert 'id="notifications-btn"' in html
    assert 'id="notifications-badge"' in html
    assert 'id="notifications-dropdown"' in html
    assert 'id="notifications-mark-all-btn"' in html
    assert 'id="notifications-list"' in html
