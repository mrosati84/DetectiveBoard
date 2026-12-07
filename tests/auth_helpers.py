"""Shared cookie-based authentication helpers for the test suite."""

from http.cookies import SimpleCookie
from typing import Any

from detectiveboard.config import AUTH_COOKIE_NAME


def extract_auth_cookie(response: Any) -> str:
    """Extract the session JWT from ``Set-Cookie`` headers on ``response``."""
    cookies = SimpleCookie()
    for header in response.headers.getlist("Set-Cookie"):
        cookies.load(header)
    assert AUTH_COOKIE_NAME in cookies, f"{AUTH_COOKIE_NAME} cookie was not set"
    return cookies[AUTH_COOKIE_NAME].value


def auth_cookie_header(
    token: str, extra: dict[str, str] | None = None
) -> dict[str, str]:
    """Return a ``Cookie`` header dict carrying the auth session JWT."""
    headers: dict[str, str] = {"Cookie": f"{AUTH_COOKIE_NAME}={token}"}
    if extra:
        headers.update(extra)
    return headers
