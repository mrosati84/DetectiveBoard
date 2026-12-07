from dotenv import load_dotenv

_ = load_dotenv()

import os
from typing import cast

from flask import Flask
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
from detectiveboard.config import BASE_DIR, load_config
from detectiveboard.errors import register_error_handlers
from detectiveboard.extensions import limiter, socketio
from detectiveboard.realtime import (
    configure_realtime_store,
    register_realtime_handlers,
)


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
    app.register_blueprint(connections_blueprint)
    app.register_blueprint(share_blueprint)
    app.register_blueprint(collaborators_blueprint)
    app.register_blueprint(notifications_blueprint)
    app.register_blueprint(feedback_blueprint)

    register_error_handlers(app)
    return app
