#!/bin/sh
set -e

echo "Running database migrations..."
alembic upgrade head

echo "Syncing published updates..."
python -m detectiveboard.sync_updates

echo "Starting application on port 8080..."
# Pinned to 1 gevent-websocket worker by default because realtime session/presence
# state and rate limiting default to process-local memory when REDIS_URL is unset.
# To scale horizontally, install `redis`, set REDIS_URL and RATE_LIMIT_STORAGE_URI,
# and configure sticky sessions at the load balancer before increasing --workers.
exec gunicorn \
  --bind 0.0.0.0:8080 \
  --worker-class geventwebsocket.gunicorn.workers.GeventWebSocketWorker \
  --workers 1 \
  --timeout 120 \
  --access-logfile - \
  --error-logfile - \
  app:app
