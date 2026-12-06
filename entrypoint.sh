#!/bin/sh
set -e

echo "Running database migrations..."
alembic upgrade head

echo "Syncing published updates..."
python -m detectiveboard.sync_updates

echo "Starting application on port 8080..."
exec gunicorn \
  --bind 0.0.0.0:8080 \
  --worker-class geventwebsocket.gunicorn.workers.GeventWebSocketWorker \
  --workers 1 \
  --timeout 120 \
  --access-logfile - \
  --error-logfile - \
  app:app
