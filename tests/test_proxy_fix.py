"""Tests for ProxyFix x_for configuration and proxy-aware rate limiting."""

import pytest
from flask import Flask, request
from flask.testing import FlaskClient
from flask_socketio import SocketIO
from werkzeug.middleware.proxy_fix import ProxyFix

import detectiveboard as detectiveboard_pkg
from app import app
from detectiveboard import create_app
from detectiveboard.config import DEFAULT_TRUSTED_PROXY_HOPS, parse_trusted_proxy_hops


def _find_proxy_fix(flask_app: Flask) -> ProxyFix:
    """Walk WSGI middleware wrappers on ``flask_app`` to locate ``ProxyFix``."""
    current: object = flask_app.wsgi_app
    for _ in range(10):
        if isinstance(current, ProxyFix):
            return current
        next_app = getattr(current, "wsgi_app", None) or getattr(current, "app", None)
        if next_app is None or next_app is current:
            break
        current = next_app
    raise AssertionError(f"ProxyFix not found in WSGI stack of {flask_app!r}")


def _make_isolated_app(
    monkeypatch: pytest.MonkeyPatch, trusted_proxy_hops: str | None
) -> Flask:
    """Build a fresh Flask app without mutating the shared Socket.IO singleton."""
    if trusted_proxy_hops is None:
        monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    else:
        monkeypatch.setenv("TRUSTED_PROXY_HOPS", trusted_proxy_hops)
    monkeypatch.setattr(detectiveboard_pkg, "socketio", SocketIO())
    monkeypatch.setattr(detectiveboard_pkg, "register_realtime_handlers", lambda: None)
    isolated = create_app()
    isolated.config["TESTING"] = True
    return isolated


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, DEFAULT_TRUSTED_PROXY_HOPS),
        ("", DEFAULT_TRUSTED_PROXY_HOPS),
        ("   ", DEFAULT_TRUSTED_PROXY_HOPS),
        ("0", 0),
        ("1", 1),
        ("2", 2),
        (" 3 ", 3),
    ],
)
def test_parse_trusted_proxy_hops_valid(raw: str | None, expected: int) -> None:
    assert parse_trusted_proxy_hops(raw) == expected


@pytest.mark.parametrize("raw", ["-1", "-10", "abc", "1.5", "true"])
def test_parse_trusted_proxy_hops_invalid(raw: str) -> None:
    with pytest.raises(ValueError, match="TRUSTED_PROXY_HOPS"):
        parse_trusted_proxy_hops(raw)


def test_default_app_configures_proxy_fix_x_for_one() -> None:
    assert app.config["TRUSTED_PROXY_HOPS"] == 1
    proxy_fix = _find_proxy_fix(app)
    assert proxy_fix.x_for == 1
    assert proxy_fix.x_proto == 1
    assert proxy_fix.x_host == 1


def test_remote_addr_reflects_x_forwarded_for_single_hop(client: FlaskClient) -> None:
    with client:
        resp = client.get(
            "/health",
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert resp.status_code == 200
        assert request.remote_addr == "203.0.113.10"


def test_remote_addr_uses_rightmost_hop_in_multi_hop_chain(client: FlaskClient) -> None:
    with client:
        resp = client.get(
            "/health",
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
            headers={"X-Forwarded-For": "198.51.100.99, 203.0.113.10"},
        )
        assert resp.status_code == 200
        # With x_for=1, the leftmost spoofed IP is ignored; the proxy-appended IP wins.
        assert request.remote_addr == "203.0.113.10"


def test_remote_addr_falls_back_when_no_forwarded_header(client: FlaskClient) -> None:
    with client:
        resp = client.get("/health", environ_base={"REMOTE_ADDR": "10.0.0.1"})
        assert resp.status_code == 200
        assert request.remote_addr == "10.0.0.1"


def test_rate_limit_distinguishes_clients_via_x_forwarded_for(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "RATE_LIMIT_AUTH", "2 per minute")
    proxy_env = {"REMOTE_ADDR": "10.0.0.1"}

    # Client A consumes its 2-request budget behind the shared proxy.
    for _ in range(2):
        resp = client.post(
            "/api/auth/login",
            json={},
            environ_base=proxy_env,
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert resp.status_code == 400

    # Client A is now rate-limited.
    resp_a_blocked = client.post(
        "/api/auth/login",
        json={},
        environ_base=proxy_env,
        headers={"X-Forwarded-For": "203.0.113.10"},
    )
    assert resp_a_blocked.status_code == 429

    # Client B behind the exact same proxy is NOT rate-limited.
    resp_b = client.post(
        "/api/auth/login",
        json={},
        environ_base=proxy_env,
        headers={"X-Forwarded-For": "203.0.113.20"},
    )
    assert resp_b.status_code == 400


def test_rate_limit_cannot_be_bypassed_by_spoofing_leftmost_xff(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "RATE_LIMIT_AUTH", "2 per minute")
    proxy_env = {"REMOTE_ADDR": "10.0.0.1"}

    # Exhaust Client A's limit.
    for _ in range(2):
        resp = client.post(
            "/api/auth/login",
            json={},
            environ_base=proxy_env,
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert resp.status_code == 400

    # Client A tries prepending rotating fake IPs; the proxy appends Client A's real IP.
    for spoofed_ip in ("198.51.100.1", "198.51.100.2", "198.51.100.3"):
        resp = client.post(
            "/api/auth/login",
            json={},
            environ_base=proxy_env,
            headers={"X-Forwarded-For": f"{spoofed_ip}, 203.0.113.10"},
        )
        assert resp.status_code == 429


def test_trusted_proxy_hops_zero_disables_x_for_trust(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    isolated = _make_isolated_app(monkeypatch, "0")
    isolated.config["RATE_LIMIT_AUTH"] = "2 per minute"

    assert isolated.config["TRUSTED_PROXY_HOPS"] == 0
    assert _find_proxy_fix(isolated).x_for == 0

    proxy_env = {"REMOTE_ADDR": "10.0.0.1"}
    with isolated.test_client() as isolated_client:
        resp = isolated_client.get(
            "/health",
            environ_base=proxy_env,
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert resp.status_code == 200
        assert request.remote_addr == "10.0.0.1"

        # With x_for=0, different X-Forwarded-For values share REMOTE_ADDR's bucket.
        for fake_ip in ("203.0.113.10", "203.0.113.20"):
            res = isolated_client.post(
                "/api/auth/login",
                json={},
                environ_base=proxy_env,
                headers={"X-Forwarded-For": fake_ip},
            )
            assert res.status_code == 400

        blocked = isolated_client.post(
            "/api/auth/login",
            json={},
            environ_base=proxy_env,
            headers={"X-Forwarded-For": "203.0.113.30"},
        )
        assert blocked.status_code == 429


def test_trusted_proxy_hops_two_selects_second_hop_from_right(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    isolated = _make_isolated_app(monkeypatch, "2")
    assert _find_proxy_fix(isolated).x_for == 2

    with isolated.test_client() as isolated_client:
        resp = isolated_client.get(
            "/health",
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
            headers={"X-Forwarded-For": "198.51.100.99, 203.0.113.10, 10.0.0.2"},
        )
        assert resp.status_code == 200
        assert request.remote_addr == "203.0.113.10"


def test_create_app_rejects_invalid_trusted_proxy_hops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="TRUSTED_PROXY_HOPS"):
        _make_isolated_app(monkeypatch, "-1")
