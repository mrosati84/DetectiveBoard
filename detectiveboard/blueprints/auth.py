"""Authentication API endpoints."""

from datetime import UTC, datetime
from typing import cast

import jwt as pyjwt
from flask import Blueprint, Response, current_app, jsonify, make_response, request
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from detectiveboard.auth import (
    AUTH_COOKIE_NAME,
    clear_auth_cookie,
    create_token,
    current_user_id,
    decode_token,
    json_body,
    require_auth,
    set_auth_cookie,
)
from detectiveboard.config import PASSWORD_MAX_LEN, USERNAME_MAX_LEN
from detectiveboard.database import db_session
from detectiveboard.extensions import limiter
from detectiveboard.services import accounts
from detectiveboard.validation import InvalidRequestError

bp = Blueprint("auth", __name__)


def _parse_credentials(data: dict[str, object]) -> tuple[str, str]:
    raw_username = data.get("username")
    raw_password = data.get("password")
    if raw_username is not None and not isinstance(raw_username, str):
        raise InvalidRequestError("Username must be a string")
    if raw_password is not None and not isinstance(raw_password, str):
        raise InvalidRequestError("Password must be a string")
    username = (raw_username or "").strip().lower()
    password = raw_password or ""
    if not username or not password:
        raise InvalidRequestError("Username and password are required")
    if len(username) > USERNAME_MAX_LEN:
        raise InvalidRequestError(
            f"Username must be at most {USERNAME_MAX_LEN} characters"
        )
    if len(password) > PASSWORD_MAX_LEN:
        raise InvalidRequestError(
            f"Password must be at most {PASSWORD_MAX_LEN} characters"
        )
    return username, password


@bp.route("/api/auth/register", methods=["POST"])
@limiter.limit(lambda: cast("str", current_app.config["RATE_LIMIT_AUTH"]))
def register() -> Response | tuple[Response, int]:
    data = json_body()
    username, password = _parse_credentials(data)
    if "@" in username:
        return jsonify({"error": "Username cannot contain @"}), 400
    if any(ch.isspace() for ch in username):
        return jsonify({"error": "Username cannot contain spaces"}), 400
    if "," in username:
        return jsonify({"error": "Username cannot contain commas"}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400

    password_hash = generate_password_hash(password)
    with db_session() as session:
        try:
            user = accounts.create_user(session, username, password_hash)
            session.commit()
        except IntegrityError:
            session.rollback()
            return jsonify({"error": "Username already taken"}), 409

    user_id = cast("int", user["id"])
    token = create_token(user_id)
    resp = make_response(
        jsonify({"user": {"id": user_id, "username": cast("str", user["username"])}}),
        201,
    )
    return set_auth_cookie(resp, token)


@bp.route("/api/auth/login", methods=["POST"])
@limiter.limit(lambda: cast("str", current_app.config["RATE_LIMIT_AUTH"]))
def login() -> Response | tuple[Response, int]:
    data = json_body()
    username, password = _parse_credentials(data)

    with db_session() as session:
        user = accounts.get_user_by_username(session, username)

    if not user or not check_password_hash(
        cast("str", user["password_hash"]), password
    ):
        return jsonify({"error": "Invalid username or password"}), 401

    user_id = cast("int", user["id"])
    token = create_token(user_id)
    resp = make_response(
        jsonify({"user": {"id": user_id, "username": cast("str", user["username"])}}),
        200,
    )
    return set_auth_cookie(resp, token)


@bp.route("/api/auth/logout", methods=["POST"])
def logout() -> Response:
    token = (request.cookies.get(AUTH_COOKIE_NAME) or "").strip()
    if token:
        try:
            payload = decode_token(token)
        except pyjwt.InvalidTokenError:
            payload = None

        if payload is not None:
            raw_jti = payload.get("jti")
            raw_user_id = payload.get("user_id")
            raw_exp = payload.get("exp")
            if (
                isinstance(raw_jti, str)
                and raw_jti.strip()
                and isinstance(raw_user_id, int)
                and not isinstance(raw_user_id, bool)
                and isinstance(raw_exp, (int, float))
                and not isinstance(raw_exp, bool)
            ):
                expires_at = datetime.fromtimestamp(float(raw_exp), tz=UTC)
                with db_session() as session:
                    if accounts.get_user_by_id(session, raw_user_id) is not None:
                        accounts.revoke_token(
                            session, raw_jti.strip(), raw_user_id, expires_at
                        )
                        session.commit()

    resp = make_response(jsonify({"ok": True}), 200)
    return clear_auth_cookie(resp)


@bp.route("/api/auth/me", methods=["GET"])
@require_auth
def get_me() -> Response | tuple[Response, int]:
    with db_session() as session:
        user = accounts.get_user_by_id(session, current_user_id())
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify(
        {"id": cast("int", user["id"]), "username": cast("str", user["username"])}
    )
