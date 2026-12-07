"""Authentication API endpoints."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from detectiveboard.auth import (
    create_token,
    current_user_id,
    json_body,
    require_auth,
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
def register() -> tuple[Response, int]:
    data = json_body()
    username, password = _parse_credentials(data)
    if "@" in username:
        return jsonify({"error": "Username cannot contain @"}), 400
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

    token = create_token(cast("int", user["id"]))
    return jsonify({"token": token, "username": cast("str", user["username"])}), 201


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

    token = create_token(cast("int", user["id"]))
    return jsonify({"token": token, "username": cast("str", user["username"])})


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
