"""Flask extension singletons.

The limiter is constructed bare and initialized by the app factory via
``limiter.init_app(app)`` so that storage configuration is read from
``app.config["RATELIMIT_STORAGE_URI"]``.

``socketio`` is initialized in ``create_app()`` with an optional Redis message
queue (``REDIS_URL``) for future multi-worker scaling.
"""

import os

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_socketio import SocketIO

limiter = Limiter(key_func=get_remote_address)
socketio = SocketIO(
    cors_allowed_origins="*",
    message_queue=os.getenv("REDIS_URL") or None,
)
