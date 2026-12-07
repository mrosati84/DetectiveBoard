"""Tests for baseline HTTP security headers and Content-Security-Policy."""

from typing import cast

import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from detectiveboard import CONTENT_SECURITY_POLICY


def _parse_csp(header: str) -> dict[str, set[str]]:
    directives: dict[str, set[str]] = {}
    for raw_part in header.split(";"):
        part = raw_part.strip()
        if not part:
            continue
        tokens = part.split()
        directives[tokens[0]] = set(tokens[1:])
    return directives


def _assert_standard_security_headers(resp: TestResponse) -> None:
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert resp.headers.get("Permissions-Policy") == "camera=(), microphone=(), geolocation=()"
    assert resp.headers.get("Content-Security-Policy") == CONTENT_SECURITY_POLICY


@pytest.mark.parametrize(
    ("path", "expected_status"),
    [
        ("/", 200),
        ("/board", 200),
        ("/health", 200),
        ("/api/boards", 401),
        ("/share/nonexistent-token", 404),
        ("/this-page-does-not-exist", 404),
        ("/static/css/style.css", 200),
        ("/assets/detectiveboard-logo.svg", 200),
    ],
)
def test_security_headers_attached_across_routes(
    client: FlaskClient, path: str, expected_status: int
) -> None:
    resp = client.get(path)
    assert resp.status_code == expected_status
    _assert_standard_security_headers(resp)


def test_security_headers_on_authenticated_api_and_valid_share_page(client: FlaskClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "headers_tester", "password": "password123"},
    )
    assert reg.status_code == 201
    _assert_standard_security_headers(reg)

    from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

    token = extract_auth_cookie(reg)
    auth_headers = auth_cookie_header(token)

    me_resp = client.get("/api/auth/me", headers=auth_headers)
    assert me_resp.status_code == 200
    _assert_standard_security_headers(me_resp)

    board_resp = client.post("/api/boards", json={"name": "Case 42"}, headers=auth_headers)
    assert board_resp.status_code == 201
    _assert_standard_security_headers(board_resp)
    board_id = cast("int", board_resp.get_json()["id"])

    share_enable = client.post(f"/api/boards/{board_id}/share", headers=auth_headers)
    assert share_enable.status_code == 200
    _assert_standard_security_headers(share_enable)
    share_token = cast("str", share_enable.get_json()["share_token"])

    share_page = client.get(f"/share/{share_token}")
    assert share_page.status_code == 200
    _assert_standard_security_headers(share_page)

    share_api = client.get(f"/api/share/{share_token}")
    assert share_api.status_code == 200
    _assert_standard_security_headers(share_api)


def test_csp_directives_match_baseline_and_template_origins(client: FlaskClient) -> None:
    resp = client.get("/board")
    assert resp.status_code == 200
    csp_header = resp.headers.get("Content-Security-Policy")
    assert csp_header is not None

    directives = _parse_csp(csp_header)
    assert directives["default-src"] == {"'self'"}
    assert directives["frame-ancestors"] == {"'none'"}
    assert directives["object-src"] == {"'none'"}
    assert directives["base-uri"] == {"'self'"}
    assert directives["form-action"] == {"'self'", "https://www.paypal.com"}
    assert directives["script-src"] == {"'self'", "https://gc.zgo.at"}
    assert "'unsafe-inline'" not in directives["script-src"]
    assert directives["style-src"] == {"'self'", "'unsafe-inline'"}
    assert directives["font-src"] == {"'self'", "data:"}
    assert directives["img-src"] == {
        "'self'",
        "data:",
        "blob:",
        "https://www.paypalobjects.com",
        "https://www.paypal.com",
        "https://detectiveboard.goatcounter.com",
    }
    assert directives["connect-src"] == {
        "'self'",
        "ws:",
        "wss:",
        "https://detectiveboard.goatcounter.com",
    }


@pytest.mark.parametrize("path", ["/", "/board", "/health"])
def test_hsts_omitted_on_plain_http(client: FlaskClient, path: str) -> None:
    resp = client.get(path)
    assert resp.status_code == 200
    assert "Strict-Transport-Security" not in resp.headers


def test_hsts_omitted_when_forwarded_proto_is_http(client: FlaskClient) -> None:
    resp = client.get("/", headers={"X-Forwarded-Proto": "http"})
    assert resp.status_code == 200
    assert "Strict-Transport-Security" not in resp.headers


def test_hsts_omitted_when_leftmost_forwarded_proto_is_spoofed(client: FlaskClient) -> None:
    resp = client.get("/", headers={"X-Forwarded-Proto": "https, http"})
    assert resp.status_code == 200
    assert "Strict-Transport-Security" not in resp.headers


@pytest.mark.parametrize("path", ["/", "/board", "/health"])
def test_hsts_present_on_https_base_url(client: FlaskClient, path: str) -> None:
    resp = client.get(path, base_url="https://detectiveboard.it.com")
    assert resp.status_code == 200
    assert resp.headers.get("Strict-Transport-Security") == "max-age=31536000; includeSubDomains"


@pytest.mark.parametrize("path", ["/", "/board", "/health"])
def test_hsts_present_with_x_forwarded_proto_https(client: FlaskClient, path: str) -> None:
    resp = client.get(path, headers={"X-Forwarded-Proto": "https"})
    assert resp.status_code == 200
    assert resp.headers.get("Strict-Transport-Security") == "max-age=31536000; includeSubDomains"
