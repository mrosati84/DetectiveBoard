import os

from detectiveboard import create_app
from detectiveboard.extensions import socketio

PORT = os.environ.get("PORT")

if PORT is None:
    PORT = 5000
else:
    PORT = int(PORT)

app = create_app()

if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=PORT, debug=True)
