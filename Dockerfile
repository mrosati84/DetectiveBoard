# ──────────────────────────────────────────────
# Stage 1: builder — installa le dipendenze con uv
# ──────────────────────────────────────────────
FROM python:3.13-slim AS builder

# Copia uv dall'immagine ufficiale con versione fissata (nessuna installazione extra)
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /uvx /bin/

WORKDIR /app

# Copia i file di lock prima del codice per sfruttare la cache Docker
COPY pyproject.toml uv.lock ./

# Installa le dipendenze (senza il progetto stesso, per il caching)
RUN uv sync --frozen --no-dev --no-install-project

# Copia il codice e installa il progetto
COPY . .
RUN uv sync --frozen --no-dev

# ──────────────────────────────────────────────
# Stage 2: final — immagine di runtime minimale
# ──────────────────────────────────────────────
FROM python:3.13-slim

# Utente non-root dedicato per l'esecuzione a runtime
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --no-create-home --shell /usr/sbin/nologin appuser

WORKDIR /app

# Copia il virtualenv già costruito dallo stage builder
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv

# Copia solo i file applicativi necessari a runtime
COPY --from=builder --chown=appuser:appuser /app/app.py         ./app.py
COPY --from=builder --chown=appuser:appuser /app/detectiveboard ./detectiveboard
COPY --from=builder --chown=appuser:appuser /app/alembic.ini    ./alembic.ini
COPY --from=builder --chown=appuser:appuser /app/entrypoint.sh  ./entrypoint.sh
COPY --from=builder --chown=appuser:appuser /app/templates      ./templates
COPY --from=builder --chown=appuser:appuser /app/content        ./content
COPY --from=builder --chown=appuser:appuser /app/static         ./static
COPY --from=builder --chown=appuser:appuser /app/assets         ./assets
COPY --from=builder --chown=appuser:appuser /app/migrations     ./migrations

# Attiva il virtualenv impostando PATH
ENV VIRTUAL_ENV=/app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# Buone pratiche Python in container
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Crea il mount point del volume, il symlink per il serving statico, imposta
# la proprietà per appuser e rende eseguibile l'entrypoint.
# Il symlink /app/static/uploads -> /mnt/uploads permette a Flask di servire
# le immagini da /static/uploads/ leggendo direttamente dal volume Railway.
RUN mkdir -p /mnt/uploads \
    && rm -rf /app/static/uploads \
    && ln -s /mnt/uploads /app/static/uploads \
    && chown appuser:appuser /app /mnt/uploads \
    && chown -h appuser:appuser /app/static/uploads \
    && chmod +x /app/entrypoint.sh

USER appuser

EXPOSE 8080

ENTRYPOINT ["/app/entrypoint.sh"]
