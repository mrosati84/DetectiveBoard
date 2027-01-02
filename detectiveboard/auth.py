"""Authentication helpers: token creation, HttpOnly cookie helpers, and request guards."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import wraps
from typing import cast

import jwt as pyjwt
from flask import Response, current_app, g, jsonify, request

from detectiveboard.config import AUTH_COOKIE_NAME, TOKEN_EXPIRY_DAYS
from detectiveboard.database import db_session
from detectiveboard.services import accounts
from detectiveboard.validation import json_body

__all__ = [
    "AUTH_COOKIE_NAME",
    "authenticated_user_id",
    "clear_auth_cookie",
    "cookie_secure",
    "create_token",
    "current_user_id",
    "decode_token",
    "json_body",
    "require_auth",
    "set_auth_cookie",
]


def create_token(user_id: int) -> str:
    payload: dict[str, object] = {
        "user_id": user_id,
        "jti": str(uuid.uuid4()),
        "exp": datetime.now(UTC) + timedelta(days=TOKEN_EXPIRY_DAYS),
    }
    return pyjwt.encode(
        payload, cast("str", current_app.config["SECRET_KEY"]), algorithm="HS256"
    )


def decode_token(token: str) -> dict[str, object]:
    """Decode and verify a JWT issued by :func:`create_token`."""
    return cast(
        "dict[str, object]",
        pyjwt.decode(
            token,
            cast("str", current_app.config["SECRET_KEY"]),
            algorithms=["HS256"],
        ),
    )


def cookie_secure() -> bool:
    """Determine whether the auth cookie should carry the ``Secure`` attribute."""
    configured = current_app.config.get("COOKIE_SECURE")
    if isinstance(configured, bool):
        return configured
    return request.is_secure


def set_auth_cookie(response: Response, token: str) -> Response:
    """Attach the signed session JWT as an HttpOnly SameSite=Lax cookie."""
    response.set_cookie(
        AUTH_COOKIE_NAME,
        token,
        max_age=TOKEN_EXPIRY_DAYS * 86400,
        httponly=True,
        secure=cookie_secure(),
        samesite="Lax",
        path="/",
    )
    return response


def clear_auth_cookie(response: Response) -> Response:
    """Expire and remove the session cookie."""
    response.delete_cookie(
        AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cookie_secure(),
        samesite="Lax",
    )
    return response


def current_user_id() -> int:
    return cast("int", g.user_id)


def _resolve_request_user() -> tuple[int | None, str | None]:
    token = (request.cookies.get(AUTH_COOKIE_NAME) or "").strip()
    if not token:
        return None, "Authentication required"
    try:
        payload = decode_token(token)
    except pyjwt.ExpiredSignatureError:
        return None, "Token expired"
    except pyjwt.InvalidTokenError:
        return None, "Invalid token"

    raw_user_id = payload.get("user_id")
    raw_jti = payload.get("jti")
    if (
        isinstance(raw_user_id, bool)
        or not isinstance(raw_user_id, int)
        or not isinstance(raw_jti, str)
        or not raw_jti.strip()
    ):
        return None, "Invalid token"

    jti = raw_jti.strip()
    with db_session() as session:
        if accounts.is_token_revoked(session, jti):
            return None, "Token revoked"
        if accounts.get_user_by_id(session, raw_user_id) is None:
            return None, "Invalid token"

    return raw_user_id, None


def authenticated_user_id() -> int | None:
    """Return the authenticated user's id for the current request, or ``None``."""
    user_id, _ = _resolve_request_user()
    return user_id


def require_auth[F: Callable[..., object]](f: F) -> F:
    @wraps(f)
    def decorated(*args: object, **kwargs: object) -> object:
        user_id, error = _resolve_request_user()
        if user_id is None:
            return jsonify({"error": error}), 401
        g.user_id = user_id
        return f(*args, **kwargs)

    return cast("F", decorated)
