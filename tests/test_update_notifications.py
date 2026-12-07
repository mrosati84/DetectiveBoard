"""Tests for deploy-time update notification sync and API serialization."""

from __future__ import annotations

import textwrap
import uuid
from pathlib import Path
from typing import cast

from flask.testing import FlaskClient
from sqlalchemy import inspect, select
from werkzeug.test import TestResponse

from detectiveboard.database import db_session, get_engine
from detectiveboard.models import BroadcastedUpdate
from detectiveboard.sync_updates import run_sync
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


def _register(client: FlaskClient, username: str | None = None) -> tuple[str, str]:
    if username is None:
        username = _unique_username()
    resp = client.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD}
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = _json(resp)
    user = cast("dict[str, object]", body["user"])
    return extract_auth_cookie(resp), cast("str", user["username"])


def _write_post(directory: Path, filename: str, frontmatter: str) -> Path:
    path = directory / filename
    cleaned = textwrap.dedent(frontmatter).strip()
    path.write_text(f"---\n{cleaned}\n---\n\nBody text.\n", encoding="utf-8")
    return path


def test_broadcasted_updates_table_and_update_slug_column_exist() -> None:
    inspector = inspect(get_engine())
    assert inspector.has_table("broadcasted_updates")
    bu_cols = {col["name"] for col in inspector.get_columns("broadcasted_updates")}
    assert bu_cols == {"slug", "broadcasted_at"}

    notif_cols = {col["name"] for col in inspector.get_columns("notifications")}
    assert "update_slug" in notif_cols


def test_sync_updates_broadcasts_once_and_is_idempotent(
    client: FlaskClient, tmp_path: Path
) -> None:
    alice_token, _ = _register(client, _unique_username("alice"))
    bob_token, _ = _register(client, _unique_username("bob"))

    _write_post(
        tmp_path,
        "2026-12-06-real-time-collab.md",
        """
        title: Real-time collaboration
        date: 2026-12-06
        summary: Work together live.
        tag: Feature
        notify: true
        draft: false
        """,
    )

    first_run = run_sync(tmp_path)
    assert first_run == ["real-time-collab"]

    # Re-running is a no-op
    second_run = run_sync(tmp_path)
    assert second_run == []

    for token in (alice_token, bob_token):
        body = _json(client.get("/api/notifications", headers=_auth(token)))
        assert body["unread_count"] == 1
        items = cast("list[dict[str, object]]", body["notifications"])
        assert len(items) == 1
        assert items[0]["type"] == "update"
        assert items[0]["update_slug"] == "real-time-collab"
        assert items[0]["title"] == "Real-time collaboration"
        assert items[0]["board_id"] is None
        assert items[0]["is_read"] is False


def test_sync_updates_skips_draft_and_notify_false(
    client: FlaskClient, tmp_path: Path
) -> None:
    alice_token, _ = _register(client, _unique_username("alice"))

    _write_post(
        tmp_path,
        "2026-12-01-draft-post.md",
        """
        title: Draft Post
        date: 2026-12-01
        summary: Not published.
        draft: true
        notify: true
        """,
    )
    _write_post(
        tmp_path,
        "2026-12-02-silent-post.md",
        """
        title: Silent Post
        date: 2026-12-02
        summary: Published without bell notification.
        draft: false
        notify: false
        """,
    )
    _write_post(
        tmp_path,
        "2026-12-03-loud-post.md",
        """
        title: Loud Post
        date: 2026-12-03
        summary: Published with bell notification.
        """,
    )

    broadcasted = run_sync(tmp_path)
    assert broadcasted == ["loud-post"]

    body = _json(client.get("/api/notifications", headers=_auth(alice_token)))
    assert body["unread_count"] == 1
    items = cast("list[dict[str, object]]", body["notifications"])
    assert [item["update_slug"] for item in items] == ["loud-post"]

    with db_session() as session:
        slugs = list(session.execute(select(BroadcastedUpdate.slug)).scalars().all())
    assert slugs == ["loud-post"]


def test_sync_updates_only_targets_existing_users(
    client: FlaskClient, tmp_path: Path
) -> None:
    existing_token, _ = _register(client, _unique_username("existing"))

    _write_post(
        tmp_path,
        "2026-12-06-launch.md",
        """
        title: Big Launch
        date: 2026-12-06
        summary: Shipped today.
        """,
    )

    assert run_sync(tmp_path) == ["launch"]

    # User who signs up after deploy should NOT receive past update notifications
    late_token, _ = _register(client, _unique_username("late"))
    assert run_sync(tmp_path) == []

    existing_body = _json(client.get("/api/notifications", headers=_auth(existing_token)))
    assert existing_body["unread_count"] == 1

    late_body = _json(client.get("/api/notifications", headers=_auth(late_token)))
    assert late_body["unread_count"] == 0
    assert late_body["notifications"] == []


def test_update_notification_read_and_mark_all_read_flow(
    client: FlaskClient, tmp_path: Path
) -> None:
    token, _ = _register(client, _unique_username("reader"))

    _write_post(
        tmp_path,
        "2026-12-05-first.md",
        """
        title: First Update
        date: 2026-12-05
        summary: First.
        """,
    )
    _write_post(
        tmp_path,
        "2026-12-06-second.md",
        """
        title: Second Update
        date: 2026-12-06
        summary: Second.
        """,
    )

    assert run_sync(tmp_path) == ["first", "second"]

    body = _json(client.get("/api/notifications", headers=_auth(token)))
    assert body["unread_count"] == 2
    items = cast("list[dict[str, object]]", body["notifications"])
    # Newest update appears first
    assert [item["update_slug"] for item in items] == ["second", "first"]

    first_id = cast("int", items[0]["id"])
    patch_resp = client.patch(
        f"/api/notifications/{first_id}/read", headers=_auth(token)
    )
    assert patch_resp.status_code == 200
    patched = cast("dict[str, object]", _json(patch_resp)["notification"])
    assert patched["is_read"] is True
    assert patched["update_slug"] == "second"
    assert patched["title"] == "Second Update"

    after_one = _json(client.get("/api/notifications", headers=_auth(token)))
    assert after_one["unread_count"] == 1

    read_all = client.post("/api/notifications/read-all", headers=_auth(token))
    assert read_all.status_code == 200
    assert _json(read_all)["updated"] == 1

    done = _json(client.get("/api/notifications", headers=_auth(token)))
    assert done["unread_count"] == 0


def test_board_notifications_dropdown_includes_all_updates_footer_link(
    client: FlaskClient,
) -> None:
    html = client.get("/board").get_data(as_text=True)
    assert 'id="notifications-all-updates-link"' in html
    assert 'href="/updates/"' in html
    assert 'All updates &rarr;' in html

