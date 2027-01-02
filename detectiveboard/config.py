"""Application configuration constants and environment-driven settings."""

import os
import re
from pathlib import Path

from flask import Flask

BASE_DIR = Path(__file__).resolve().parent.parent

MAX_IMAGE_BYTES = 1 * 1024 * 1024
MAX_MULTIPART_OVERHEAD_BYTES = 64 * 1024
UPLOAD_TOO_LARGE_MESSAGE = "File too large. Maximum image size is 1 MB."
TOKEN_EXPIRY_DAYS = 30
AUTH_COOKIE_NAME = "detectiveboard_session"
ALLOWED_CARD_COLORS: set[str] = {"#f5e6c8", "#f5d0c8", "#d5e8d0", "#2a1e14"}
ALLOWED_SYMBOL_TYPES: set[str] = {
    "x",
    "circle",
    "square",
    "triangle",
    "arrow",
    "question",
    "exclamation",
    "check",
    "house",
    "person",
    "star",
    "skull",
    "magnifier",
    "key",
    "pin",
    "eye",
}
ALLOWED_SYMBOL_COLORS: set[str] = {
    "#d9412e",
    "#2a1e14",
    "#f5e6c8",
    "#2e8b57",
    "#e8b931",
}
DEFAULT_SYMBOL_COLOR = "#d9412e"
DEFAULT_SITE_URL = "https://detectiveboard.it.com"
DEFAULT_INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
DEFAULT_GITHUB_REPO = "mrosati84/DetectiveBoard"
DEFAULT_TRUSTED_PROXY_HOPS = 1
FEEDBACK_TITLE_MAX_LEN = 200
FEEDBACK_DESCRIPTION_MAX_LEN = 4000
MAX_BATCH_POSITION_ITEMS = 200
MAX_PASTE_ITEMS = 100
MAX_PASTE_CONNECTIONS = 500

USERNAME_MAX_LEN = 50
PASSWORD_MAX_LEN = 128
BOARD_NAME_MAX_LEN = 100
CARD_TITLE_MAX_LEN = 200
CARD_DESCRIPTION_MAX_LEN = 5000
NOTE_CONTENT_MAX_LEN = 5000

CARD_MIN_WIDTH = 150
CARD_MAX_WIDTH = 800
CARD_MIN_HEIGHT = 40
CARD_MAX_HEIGHT = 800
NOTE_MIN_WIDTH = 120
NOTE_MAX_WIDTH = 600
NOTE_MIN_HEIGHT = 100
NOTE_MAX_HEIGHT = 600
SYMBOL_MIN_WIDTH = 40.0
SYMBOL_MAX_WIDTH = 1200.0
SYMBOL_MIN_HEIGHT = 40.0
SYMBOL_MAX_HEIGHT = 1200.0
SYMBOL_MIN_ROTATION = -360.0
SYMBOL_MAX_ROTATION = 360.0

DEFAULT_MAX_BOARDS_PER_USER = 50
DEFAULT_MAX_CARDS_PER_BOARD = 200
DEFAULT_MAX_NOTES_PER_BOARD = 200
DEFAULT_MAX_SYMBOLS_PER_BOARD = 200


_INDEXNOW_KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")


def parse_indexnow_key(raw: str | None) -> str:
    """Validate and return ``INDEXNOW_KEY`` (empty string when unset).

    IndexNow keys must be 8-128 characters of ASCII letters, digits, or hyphens.
    """
    value = (raw or "").strip()
    if not value:
        return ""
    if not _INDEXNOW_KEY_RE.match(value):
        raise ValueError(
            "INDEXNOW_KEY must be 8-128 characters containing only letters, "
            "digits, and hyphens"
        )
    return value


def parse_url_list(raw: str | None) -> list[str]:
    """Parse a comma-separated list of URLs, stripping whitespace and empty items."""
    value = (raw or "").strip()
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def parse_cors_origins(
    raw: str | None, *, default_site_url: str = DEFAULT_SITE_URL, debug: bool = False
) -> str | list[str]:
    """Parse ``CORS_ALLOWED_ORIGINS`` for Flask-SocketIO.

    - ``"*"`` allows all origins.
    - Comma-separated URLs are normalized (trimmed, trailing ``/`` stripped).
    - When unset/empty, defaults to ``[default_site_url]`` (plus localhost dev
      origins when ``debug`` is enabled).
    """
    value = (raw or "").strip()
    if value == "*":
        return "*"
    if value:
        origins = [item.strip().rstrip("/") for item in value.split(",") if item.strip()]
        if origins:
            return origins
    defaults = [default_site_url.rstrip("/")]
    if debug:
        defaults.extend(["http://127.0.0.1:5000", "http://localhost:5000"])
    return defaults


def parse_trusted_proxy_hops(raw: str | None) -> int:
    """Parse ``TRUSTED_PROXY_HOPS`` as a non-negative integer.

    Defaults to ``DEFAULT_TRUSTED_PROXY_HOPS`` (1) when unset or empty.
    Raises ``ValueError`` for non-integer or negative values.
    """
    value = (raw or "").strip()
    if not value:
        return DEFAULT_TRUSTED_PROXY_HOPS
    try:
        hops = int(value)
    except ValueError as exc:
        raise ValueError(
            f"TRUSTED_PROXY_HOPS must be a non-negative integer, got {raw!r}"
        ) from exc
    if hops < 0:
        raise ValueError(
            f"TRUSTED_PROXY_HOPS must be a non-negative integer, got {hops}"
        )
    return hops


def parse_optional_bool(raw: str | None, *, name: str) -> bool | None:
    """Parse an optional boolean environment variable.

    Returns ``None`` when unset or empty, ``True``/``False`` for recognized
    values, or raises ``ValueError``.
    """
    value = (raw or "").strip().lower()
    if not value:
        return None
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value, got {raw!r}")


def parse_positive_int(raw: str | None, *, name: str, default: int) -> int:
    """Parse an environment variable as a positive integer (>= 1).

    Defaults to ``default`` when unset or empty. Raises ``ValueError`` for
    non-integer or non-positive values.
    """
    value = (raw or "").strip()
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(
            f"{name} must be a positive integer, got {raw!r}"
        ) from exc
    if parsed < 1:
        raise ValueError(f"{name} must be a positive integer, got {parsed}")
    return parsed


def load_config(app: Flask) -> None:
    """Populate ``app.config`` from the environment.

    All environment reads happen here at call time, never at module import.
    """
    secret_key = os.getenv("SECRET_KEY")
    if not secret_key:
        raise RuntimeError("SECRET_KEY environment variable must be set")
    app.config["SECRET_KEY"] = secret_key
    app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_BYTES + MAX_MULTIPART_OVERHEAD_BYTES
    app.config["RATE_LIMIT_AUTH"] = os.getenv("RATE_LIMIT_AUTH", "5 per minute")
    app.config["RATE_LIMIT_FEEDBACK"] = os.getenv("RATE_LIMIT_FEEDBACK", "5 per hour")
    app.config["GITHUB_TOKEN"] = os.getenv("GITHUB_TOKEN", "").strip()
    app.config["GITHUB_REPO"] = (
        os.getenv("GITHUB_REPO") or DEFAULT_GITHUB_REPO
    ).strip()
    app.config["RATELIMIT_STORAGE_URI"] = os.getenv(
        "RATE_LIMIT_STORAGE_URI", "memory://"
    )
    app.config["TRUSTED_PROXY_HOPS"] = parse_trusted_proxy_hops(
        os.getenv("TRUSTED_PROXY_HOPS")
    )
    # Canonical public origin used for SEO tags, sitemap and robots.txt.
    app.config["SITE_URL"] = (os.getenv("SITE_URL") or DEFAULT_SITE_URL).rstrip("/")
    app.config["SITE_SAME_AS"] = parse_url_list(os.getenv("SITE_SAME_AS"))
    app.config["INDEXNOW_KEY"] = parse_indexnow_key(os.getenv("INDEXNOW_KEY"))
    app.config["INDEXNOW_ENDPOINT"] = (
        os.getenv("INDEXNOW_ENDPOINT") or DEFAULT_INDEXNOW_ENDPOINT
    ).strip()
    is_debug = os.getenv("FLASK_DEBUG", "").strip().lower() in {"1", "true", "yes"}
    app.config["CORS_ALLOWED_ORIGINS"] = parse_cors_origins(
        os.getenv("CORS_ALLOWED_ORIGINS"),
        default_site_url=app.config["SITE_URL"],
        debug=is_debug,
    )
    app.config["UPLOAD_FOLDER"] = (
        os.environ.get("UPLOAD_FOLDER") or ""
    ).strip() or os.path.join(str(app.static_folder), "uploads")
    app.config["MAX_BOARDS_PER_USER"] = parse_positive_int(
        os.getenv("MAX_BOARDS_PER_USER"),
        name="MAX_BOARDS_PER_USER",
        default=DEFAULT_MAX_BOARDS_PER_USER,
    )
    app.config["MAX_CARDS_PER_BOARD"] = parse_positive_int(
        os.getenv("MAX_CARDS_PER_BOARD"),
        name="MAX_CARDS_PER_BOARD",
        default=DEFAULT_MAX_CARDS_PER_BOARD,
    )
    app.config["MAX_NOTES_PER_BOARD"] = parse_positive_int(
        os.getenv("MAX_NOTES_PER_BOARD"),
        name="MAX_NOTES_PER_BOARD",
        default=DEFAULT_MAX_NOTES_PER_BOARD,
    )
    app.config["MAX_SYMBOLS_PER_BOARD"] = parse_positive_int(
        os.getenv("MAX_SYMBOLS_PER_BOARD"),
        name="MAX_SYMBOLS_PER_BOARD",
        default=DEFAULT_MAX_SYMBOLS_PER_BOARD,
    )
    app.config["COOKIE_SECURE"] = parse_optional_bool(
        os.getenv("COOKIE_SECURE"),
        name="COOKIE_SECURE",
    )
