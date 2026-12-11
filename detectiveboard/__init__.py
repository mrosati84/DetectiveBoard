from dotenv import load_dotenv

_ = load_dotenv()

import os
from typing import cast
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, request
from werkzeug.middleware.proxy_fix import ProxyFix

from detectiveboard.blueprints.auth import bp as auth_blueprint
from detectiveboard.blueprints.boards import bp as boards_blueprint
from detectiveboard.blueprints.cards import bp as cards_blueprint
from detectiveboard.blueprints.collaborators import (
    bp as collaborators_blueprint,
)
from detectiveboard.blueprints.connections import (
    bp as connections_blueprint,
)
from detectiveboard.blueprints.content import bp as content_blueprint
from detectiveboard.blueprints.feedback import bp as feedback_blueprint
from detectiveboard.blueprints.notes import bp as notes_blueprint
from detectiveboard.blueprints.notifications import (
    bp as notifications_blueprint,
)
from detectiveboard.blueprints.pages import bp as pages_blueprint
from detectiveboard.blueprints.share import bp as share_blueprint
from detectiveboard.blueprints.symbols import bp as symbols_blueprint
from detectiveboard.config import BASE_DIR, load_config
from detectiveboard.errors import register_error_handlers
from detectiveboard.extensions import limiter, socketio
from detectiveboard.realtime import (
    configure_realtime_store,
    register_realtime_handlers,
)

CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "frame-ancestors 'none'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self' https://www.paypal.com",
        "script-src 'self' https://gc.zgo.at",
        "style-src 'self' 'unsafe-inline'",
        "font-src 'self' data:",
        "img-src 'self' data: blob: https://www.paypalobjects.com https://www.paypal.com https://detectiveboard.goatcounter.com",
        "connect-src 'self' ws: wss: https://detectiveboard.goatcounter.com",
    )
)


STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _extract_origin(url: str) -> str | None:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _allowed_csrf_origins(app: Flask) -> set[str]:
    allowed = {request.host_url.rstrip("/").lower()}
    configured = app.config.get("CORS_ALLOWED_ORIGINS")
    if isinstance(configured, list):
        for item in configured:
            if isinstance(item, str):
                parsed = _extract_origin(item)
                if parsed is not None:
                    allowed.add(parsed)
    return allowed


def _register_csrf_protection(app: Flask) -> None:
    @app.before_request
    def check_csrf_origin() -> tuple[Response, int] | None:
        if request.method not in STATE_CHANGING_METHODS or not request.path.startswith(
            "/api/"
        ):
            return None

        sec_fetch_site = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_fetch_site == "cross-site":
            return jsonify({"error": "Cross-site request blocked"}), 403

        allowed = _allowed_csrf_origins(app)

        origin = request.headers.get("Origin")
        if origin is not None:
            parsed_origin = _extract_origin(origin)
            if parsed_origin is None or parsed_origin not in allowed:
                return jsonify({"error": "Invalid origin"}), 403
            return None

        referer = request.headers.get("Referer")
        if referer is not None:
            parsed_referer = _extract_origin(referer)
            if parsed_referer is None or parsed_referer not in allowed:
                return jsonify({"error": "Invalid origin"}), 403

        return None


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def add_security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if request.is_secure or request.headers.get("X-Forwarded-Proto", "").strip().lower() == "https":
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response


def create_app() -> Flask:
    app = Flask(
        __name__,
        static_folder=str(BASE_DIR / "static"),
        template_folder=str(BASE_DIR / "templates"),
    )
    load_config(app)
    proxy_hops = cast("int", app.config["TRUSTED_PROXY_HOPS"])
    # Railway's edge proxy forwards client IP, scheme, and Host; trust its
    # X-Forwarded-For/-Proto/-Host headers so request.remote_addr (used by
    # Flask-Limiter), request.scheme, and request.host reflect the client.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxy_hops, x_proto=1, x_host=1)
    limiter.init_app(app)
    redis_url = (os.getenv("REDIS_URL") or "").strip() or None
    app.config["REALTIME_STATE_BACKEND"] = configure_realtime_store(redis_url)
    socketio.init_app(
        app,
        cors_allowed_origins=app.config["CORS_ALLOWED_ORIGINS"],
        message_queue=redis_url,
    )
    register_realtime_handlers()
    os.makedirs(cast("str", app.config["UPLOAD_FOLDER"]), exist_ok=True)

    app.register_blueprint(pages_blueprint)
    app.register_blueprint(content_blueprint)
    app.register_blueprint(auth_blueprint)
    app.register_blueprint(boards_blueprint)
    app.register_blueprint(cards_blueprint)
    app.register_blueprint(notes_blueprint)
    app.register_blueprint(symbols_blueprint)
    app.register_blueprint(connections_blueprint)
    app.register_blueprint(share_blueprint)
    app.register_blueprint(collaborators_blueprint)
    app.register_blueprint(notifications_blueprint)
    app.register_blueprint(feedback_blueprint)

    register_error_handlers(app)
    _register_csrf_protection(app)
    _register_security_headers(app)
    return app
