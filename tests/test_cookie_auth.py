"""Tests for HttpOnly cookie JWT sessions, server-side revocation, and CSRF protection."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from typing import cast

import jwt as pyjwt
import pytest
from flask.testing import FlaskClient
from playwright.sync_api import Browser, sync_playwright
from playwright.sync_api import Response as PlaywrightResponse
from sqlalchemy import delete, insert, select
from werkzeug.serving import make_server
from werkzeug.test import TestResponse

from app import app
from detectiveboard.config import AUTH_COOKIE_NAME, TOKEN_EXPIRY_DAYS, parse_optional_bool
from detectiveboard.database import db_session
from detectiveboard.extensions import socketio
from detectiveboard.models import RevokedToken, User
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _parse_set_cookie(resp: TestResponse) -> SimpleCookie:
    cookies = SimpleCookie()
    for hdr in resp.headers.getlist("Set-Cookie"):
        cookies.load(hdr)
    return cookies


# ---------------------------------------------------------------------------
# Cookie attributes & config parsing
# ---------------------------------------------------------------------------


def test_parse_optional_bool() -> None:
    assert parse_optional_bool(None, name="COOKIE_SECURE") is None
    assert parse_optional_bool("", name="COOKIE_SECURE") is None
    assert parse_optional_bool("true", name="COOKIE_SECURE") is True
    assert parse_optional_bool("1", name="COOKIE_SECURE") is True
    assert parse_optional_bool("false", name="COOKIE_SECURE") is False
    assert parse_optional_bool("0", name="COOKIE_SECURE") is False
    with pytest.raises(ValueError, match="COOKIE_SECURE must be a boolean value"):
        parse_optional_bool("maybe", name="COOKIE_SECURE")


def test_register_and_login_set_httponly_cookie_without_token_in_body(
    client: FlaskClient,
) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "cookie_user", "password": "password123"},
    )
    assert reg.status_code == 201
    reg_body = reg.get_json()
    assert set(reg_body) == {"user"}
    assert "token" not in reg_body

    cookies = _parse_set_cookie(reg)
    assert AUTH_COOKIE_NAME in cookies
    morsel = cookies[AUTH_COOKIE_NAME]
    assert morsel.value
    assert morsel["httponly"] is True
    assert morsel["samesite"] == "Lax"
    assert morsel["path"] == "/"
    assert int(morsel["max-age"]) == TOKEN_EXPIRY_DAYS * 86400
    # Plain HTTP request: Secure flag omitted by default.
    assert not morsel["secure"]

    # Login over HTTPS (via ProxyFix X-Forwarded-Proto) sets Secure flag.
    login = client.post(
        "/api/auth/login",
        json={"username": "cookie_user", "password": "password123"},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert login.status_code == 200
    login_body = login.get_json()
    assert set(login_body) == {"user"}
    assert "token" not in login_body

    https_cookies = _parse_set_cookie(login)
    https_morsel = https_cookies[AUTH_COOKIE_NAME]
    assert https_morsel["httponly"] is True
    assert https_morsel["samesite"] == "Lax"
    assert https_morsel["secure"] is True


def test_cookie_secure_config_override(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "COOKIE_SECURE", True)
    reg = client.post(
        "/api/auth/register",
        json={"username": "forced_secure", "password": "password123"},
    )
    assert reg.status_code == 201
    morsel = _parse_set_cookie(reg)[AUTH_COOKIE_NAME]
    assert morsel["secure"] is True


def test_bearer_authorization_header_is_rejected(client: FlaskClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "no_bearer_user", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)

    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.get_json() == {"error": "Authentication required"}


# ---------------------------------------------------------------------------
# Cookie jar lifecycle & server-side revocation
# ---------------------------------------------------------------------------


def test_cookie_jar_login_me_logout_flow(cookie_client: FlaskClient) -> None:
    reg = cookie_client.post(
        "/api/auth/register",
        json={"username": "jar_user", "password": "password123"},
    )
    assert reg.status_code == 201

    me = cookie_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.get_json()["username"] == "jar_user"

    out = cookie_client.post("/api/auth/logout")
    assert out.status_code == 200
    assert out.get_json() == {"ok": True}

    me_after = cookie_client.get("/api/auth/me")
    assert me_after.status_code == 401


def test_logout_revokes_token_for_rest_and_socketio(client: FlaskClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "revoke_user", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)

    # Works before logout on both REST and Socket.IO.
    assert client.get("/api/auth/me", headers=auth_cookie_header(token)).status_code == 200
    ws_before = socketio.test_client(app, headers=auth_cookie_header(token))
    assert ws_before.is_connected()
    ws_before.disconnect()

    # Logout revokes the token server-side and clears the cookie.
    out = client.post("/api/auth/logout", headers=auth_cookie_header(token))
    assert out.status_code == 200
    assert out.get_json() == {"ok": True}
    cleared = _parse_set_cookie(out)[AUTH_COOKIE_NAME]
    assert cleared.value == ""

    # Second logout with the same token is idempotent.
    out_again = client.post("/api/auth/logout", headers=auth_cookie_header(token))
    assert out_again.status_code == 200
    assert out_again.get_json() == {"ok": True}

    # Replaying the revoked cookie on REST is rejected.
    replayed_me = client.get("/api/auth/me", headers=auth_cookie_header(token))
    assert replayed_me.status_code == 401
    assert replayed_me.get_json() == {"error": "Token revoked"}

    replayed_boards = client.get("/api/boards", headers=auth_cookie_header(token))
    assert replayed_boards.status_code == 401

    # Replaying the revoked cookie on Socket.IO is refused.
    ws_after = socketio.test_client(app, headers=auth_cookie_header(token))
    assert not ws_after.is_connected()


def test_logout_prunes_expired_revoked_tokens_and_handles_missing_cookie(
    client: FlaskClient,
) -> None:
    # Logout without any cookie succeeds and clears cookie.
    anon_out = client.post("/api/auth/logout")
    assert anon_out.status_code == 200
    assert anon_out.get_json() == {"ok": True}

    reg = client.post(
        "/api/auth/register",
        json={"username": "prune_user", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)
    user_id = cast("int", reg.get_json()["user"]["id"])

    with db_session() as session:
        session.execute(
            insert(RevokedToken).values(
                jti="expired-old-jti",
                user_id=user_id,
                expires_at=datetime.now(UTC) - timedelta(hours=1),
            )
        )
        session.commit()

    out = client.post("/api/auth/logout", headers=auth_cookie_header(token))
    assert out.status_code == 200

    with db_session() as session:
        jtis = set(session.scalars(select(RevokedToken.jti)).all())
    assert "expired-old-jti" not in jtis
    assert len(jtis) == 1


def test_token_without_jti_or_deleted_user_rejected(client: FlaskClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "jti_user", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)
    user_id = cast("int", reg.get_json()["user"]["id"])

    no_jti = pyjwt.encode(
        {
            "user_id": user_id,
            "exp": datetime.now(UTC) + timedelta(hours=1),
        },
        cast("str", app.config["SECRET_KEY"]),
        algorithm="HS256",
    )
    assert client.get("/api/auth/me", headers=auth_cookie_header(no_jti)).status_code == 401
    assert not socketio.test_client(app, headers=auth_cookie_header(no_jti)).is_connected()

    # Delete user from DB; previously valid token must be rejected.
    with db_session() as session:
        session.execute(delete(User).where(User.id == user_id))
        session.commit()

    assert client.get("/api/auth/me", headers=auth_cookie_header(token)).status_code == 401
    assert not socketio.test_client(app, headers=auth_cookie_header(token)).is_connected()


# ---------------------------------------------------------------------------
# CSRF origin / Sec-Fetch-Site protection
# ---------------------------------------------------------------------------


def test_csrf_blocks_cross_site_and_invalid_origins(client: FlaskClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "csrf_user", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)

    # Sec-Fetch-Site: cross-site is rejected.
    r1 = client.post(
        "/api/boards",
        json={"name": "Evil"},
        headers=auth_cookie_header(token, {"Sec-Fetch-Site": "cross-site"}),
    )
    assert r1.status_code == 403
    assert r1.get_json() == {"error": "Cross-site request blocked"}

    # Cross-origin Origin header is rejected.
    r2 = client.post(
        "/api/boards",
        json={"name": "Evil"},
        headers=auth_cookie_header(token, {"Origin": "https://evil.example"}),
    )
    assert r2.status_code == 403
    assert r2.get_json() == {"error": "Invalid origin"}

    # Origin: null is rejected.
    r3 = client.post(
        "/api/boards",
        json={"name": "Evil"},
        headers=auth_cookie_header(token, {"Origin": "null"}),
    )
    assert r3.status_code == 403
    assert r3.get_json() == {"error": "Invalid origin"}

    # Cross-origin Referer (when Origin is absent) is rejected.
    r4 = client.post(
        "/api/boards",
        json={"name": "Evil"},
        headers=auth_cookie_header(token, {"Referer": "https://evil.example/attack"}),
    )
    assert r4.status_code == 403
    assert r4.get_json() == {"error": "Invalid origin"}

    # Same-origin Origin + Sec-Fetch-Site: same-origin is allowed.
    r5 = client.post(
        "/api/boards",
        json={"name": "Legit Board"},
        headers=auth_cookie_header(
            token,
            {"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"},
        ),
    )
    assert r5.status_code == 201

    # Same-origin Referer (when Origin is absent) is allowed.
    r6 = client.post(
        "/api/boards",
        json={"name": "Legit Board 2"},
        headers=auth_cookie_header(token, {"Referer": "http://localhost/board"}),
    )
    assert r6.status_code == 201

    # GET requests are not blocked by mutation CSRF guard.
    r7 = client.get(
        "/api/boards",
        headers=auth_cookie_header(token, {"Sec-Fetch-Site": "cross-site"}),
    )
    assert r7.status_code == 200


# ---------------------------------------------------------------------------
# Server-side homepage redirect for authenticated users
# ---------------------------------------------------------------------------


def test_home_redirects_authenticated_user_server_side(client: FlaskClient) -> None:
    anon = client.get("/")
    assert anon.status_code == 200
    assert anon.mimetype == "text/html"
    assert "Cookie" in anon.vary

    reg = client.post(
        "/api/auth/register",
        json={"username": "redirect_home_user", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)

    authed = client.get("/", headers=auth_cookie_header(token))
    assert authed.status_code == 302
    assert authed.headers["Location"] == "/board"
    assert "no-store" in authed.headers.get("Cache-Control", "")
    assert "Cookie" in authed.vary

    # Content pages remain readable for authenticated users.
    guide = client.get("/guides/", headers=auth_cookie_header(token))
    assert guide.status_code == 200


def test_home_renders_for_invalid_expired_revoked_or_deleted_user_cookie(
    client: FlaskClient,
) -> None:
    assert client.get("/", headers=auth_cookie_header("not-a-jwt")).status_code == 200

    reg = client.post(
        "/api/auth/register",
        json={"username": "stale_home_user", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)
    user_id = cast("int", reg.get_json()["user"]["id"])
    secret = cast("str", app.config["SECRET_KEY"])

    expired = pyjwt.encode(
        {
            "user_id": user_id,
            "jti": "expired-home-jti",
            "exp": datetime.now(UTC) - timedelta(hours=1),
        },
        secret,
        algorithm="HS256",
    )
    assert client.get("/", headers=auth_cookie_header(expired)).status_code == 200

    no_jti = pyjwt.encode(
        {
            "user_id": user_id,
            "exp": datetime.now(UTC) + timedelta(hours=1),
        },
        secret,
        algorithm="HS256",
    )
    assert client.get("/", headers=auth_cookie_header(no_jti)).status_code == 200

    # Revoke a fresh token and verify / renders 200.
    login = client.post(
        "/api/auth/login",
        json={"username": "stale_home_user", "password": "password123"},
    )
    assert login.status_code == 200
    revoked_token = extract_auth_cookie(login)
    assert client.post("/api/auth/logout", headers=auth_cookie_header(revoked_token)).status_code == 200
    assert client.get("/", headers=auth_cookie_header(revoked_token)).status_code == 200

    # Delete user from DB; previously valid token must still render / (200).
    with db_session() as session:
        session.execute(delete(User).where(User.id == user_id))
        session.commit()

    assert client.get("/", headers=auth_cookie_header(token)).status_code == 200


# ---------------------------------------------------------------------------
# Browser E2E: HttpOnly cookie auth without localStorage token
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def cookie_live_server() -> Iterator[str]:
    server = make_server("127.0.0.1", 0, app)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()


@pytest.fixture(scope="module")
def cookie_browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            yield b
        finally:
            b.close()


def test_browser_login_uses_httponly_cookie_not_localstorage_and_logout_revokes(
    cookie_browser: Browser, cookie_live_server: str
) -> None:
    context = cookie_browser.new_context()
    page = context.new_page()
    try:
        page.goto(f"{cookie_live_server}/board", wait_until="networkidle")
        page.click("#auth-logged-out .auth-btn:has-text('Sign up')")
        page.fill("#register-username", "browser_cookie_user")
        page.fill("#register-password", "password123")
        page.click("#register-form button[type='submit']")

        page.wait_for_selector("#auth-logged-in", state="visible")
        assert page.text_content("#auth-username") == "browser_cookie_user"

        # No JWT stored in localStorage or accessible via document.cookie.
        ls_token = page.evaluate("() => localStorage.getItem('db_token')")
        assert ls_token is None
        doc_cookie = page.evaluate("() => document.cookie")
        assert AUTH_COOKIE_NAME not in doc_cookie

        # HttpOnly cookie is present in browser cookie jar.
        jar_cookies = context.cookies()
        session_cookies = [c for c in jar_cookies if c["name"] == AUTH_COOKIE_NAME]
        assert len(session_cookies) == 1
        assert session_cookies[0]["httpOnly"] is True
        assert session_cookies[0]["sameSite"] == "Lax"
        old_token = session_cookies[0]["value"]

        # Reloading /board stays authenticated via the HttpOnly cookie.
        page.reload(wait_until="networkidle")
        page.wait_for_selector("#auth-logged-in", state="visible")
        assert page.text_content("#auth-username") == "browser_cookie_user"

        # Clicking Log out calls POST /api/auth/logout and redirects to /.
        page.click("#auth-logged-in button:has-text('Log out')")
        page.wait_for_url(f"{cookie_live_server}/")

        # Old token is now revoked server-side.
        c = app.test_client(use_cookies=False)
        assert c.get("/api/auth/me", headers=auth_cookie_header(old_token)).status_code == 401
    finally:
        context.close()


def test_browser_authenticated_home_redirects_server_side_without_home_flash(
    cookie_browser: Browser, cookie_live_server: str
) -> None:
    context = cookie_browser.new_context()
    page = context.new_page()
    try:
        # Register via /board so the browser holds a valid HttpOnly session cookie.
        page.goto(f"{cookie_live_server}/board", wait_until="networkidle")
        page.click("#auth-logged-out .auth-btn:has-text('Sign up')")
        page.fill("#register-username", "browser_redirect_user")
        page.fill("#register-password", "password123")
        page.click("#register-form button[type='submit']")
        page.wait_for_selector("#auth-logged-in", state="visible")

        responses: list[tuple[str, int]] = []

        def _on_response(resp: PlaywrightResponse) -> None:
            if resp.url in (f"{cookie_live_server}/", f"{cookie_live_server}/board"):
                responses.append((resp.url, resp.status))

        page.on("response", _on_response)

        # Navigating to / while authenticated must immediately 302 to /board.
        page.goto(f"{cookie_live_server}/", wait_until="networkidle")
        assert page.url == f"{cookie_live_server}/board"
        assert page.locator("#auth-logged-in").is_visible()
        home_statuses = [status for url, status in responses if url == f"{cookie_live_server}/"]
        assert home_statuses == [302]

        # Logging out should render the homepage normally (200).
        responses.clear()
        page.click("#auth-logged-in button:has-text('Log out')")
        page.wait_for_url(f"{cookie_live_server}/")
        assert page.locator("#hero-title").is_visible()
        logout_home_statuses = [status for url, status in responses if url == f"{cookie_live_server}/"]
        assert logout_home_statuses == [200]
    finally:
        context.close()
