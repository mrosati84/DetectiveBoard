<div align="center">
  <img src="assets/detectiveboard-logo.svg" alt="DetectiveBoard logo" width="220">
  <h1>DetectiveBoard</h1>
  <p><strong>Turn clues into a case board, then connect the dots.</strong></p>
</div>

DetectiveBoard is a Flask web application for building interactive, investigator-style cork boards. Create separate boards, pin evidence cards and notes, arrange them freely, and connect related cards with red string. Accounts keep each user's boards private by default, while collaborators can edit boards together in real time over Socket.IO and optional read-only sharing links make it easy to show a finished board to anyone.

## Features

- Register and sign in with a username and password.
- Create, rename, load, and delete multiple boards.
- Add draggable evidence cards with a title, description, color, pin position, and optional JPG or PNG image.
- Add and edit draggable text notes, pan and zoom the canvas, and drag multi-selected items together.
- Select cards and draw or remove red-string connections between them.
- Mark cards inactive without removing them from the board.
- Invite collaborators by username with real-time Socket.IO sync, live presence indicators, and remote cursors.
- Receive in-app notifications for collaborator changes and published product updates.
- Export boards to PNG or PDF directly in the browser.
- Publish and revoke token-based, read-only board links.
- Store board data in PostgreSQL and uploaded images on disk.

## Technology

| Area | Technology |
| --- | --- |
| Application | Python 3.13, Flask, Jinja2 |
| Real-time | Flask-SocketIO, `gevent`, `gevent-websocket` |
| Client | Plain JavaScript (native ES modules), modular CSS, HTML, and SVG (no frontend build step) |
| Database | PostgreSQL 16 with SQLAlchemy 2.0 (ORM models + Core, `psycopg2` driver) |
| Schema migrations | Alembic |
| Authentication | Werkzeug password hashing and JWT (`PyJWT`) in `HttpOnly` `SameSite=Lax` cookies with server-side revocation |
| Configuration | `python-dotenv` |
| Abuse protection | Flask-Limiter |
| Python tooling | `uv` with a committed lockfile, `pytest`, `ruff`, `basedpyright` |
| Production server | Gunicorn (`GeventWebSocketWorker`) |
| Containers | Docker and Docker Compose |

The complete, locked dependency set is recorded in [`uv.lock`](uv.lock); direct application dependencies are declared in [`pyproject.toml`](pyproject.toml).

## Repository structure

```text
.
├── app.py                 # Thin entry point: create_app() and module-level app
├── detectiveboard/        # Application package
│   ├── __init__.py        # create_app() factory (ProxyFix, Limiter, SocketIO, CSRF, security headers, blueprints)
│   ├── config.py          # Environment-driven settings and constants
│   ├── extensions.py      # Flask-Limiter and Flask-SocketIO singletons
│   ├── database.py        # SQLAlchemy engine, db_session(), row_to_dict()
│   ├── models.py          # SQLAlchemy declarative models (including RevokedToken)
│   ├── db.py              # Session-based ownership and collaborator access helpers
│   ├── auth.py            # JWT creation/decoding, HttpOnly cookie helpers, and require_auth decorator
│   ├── validation.py      # Centralized JSON body parsing and field validation
│   ├── errors.py          # 400/404/413/429 error handlers
│   ├── realtime.py        # Cookie-authenticated Socket.IO handlers, event throttling, and room broadcasts
│   ├── realtime_store.py  # In-memory and Redis-backed realtime session/presence stores
│   ├── updates.py         # Markdown product updates loader and HTML sanitizer
│   ├── sync_updates.py    # Deploy-time CLI to broadcast published updates as notifications
│   ├── content.py         # Static content and SEO metadata helpers
│   ├── blueprints/        # Thin HTTP route handlers (pages, auth, boards, cards, notes, connections, share, collaborators, notifications, feedback, content)
│   └── services/          # SQLAlchemy Core queries and business logic per resource
├── tests/                 # pytest test suite (API contract, realtime, validation, UI, etc.)
├── templates/             # Jinja pages and reusable modal partials
│   ├── base.html
│   ├── site_base.html
│   ├── home.html          # Landing, registration, and login UI
│   ├── index.html         # Authenticated interactive board
│   ├── shared.html        # Read-only shared board
│   ├── content/           # Guides and product updates pages
│   ├── seo/               # robots.txt, sitemap.xml, site.webmanifest
│   └── partials/modals/   # Card, note, collaborators, export, feedback, help, auth, and sharing dialogs
├── static/
│   ├── css/               # Modular styles (style.css manifest importing base, board, items, header, menu-toolbar, modals, realtime, responsive)
│   ├── js/                # Native ES modules (board.js, viewport.js, realtime.js, export.js, home.js, shared.js)
│   │   ├── board/         # Modular board logic (state, yarn, cards, notes, drag, selection, stacking, modals, notifications, realtime-sync)
│   │   └── vendor/        # Vendored browser libraries (Socket.IO, html-to-image, jsPDF)
│   └── uploads/           # Default runtime card images directory (contents are gitignored)
├── content/updates/       # Markdown product updates / release notes
├── assets/                # Logo and cork-board background
├── migrations/
│   ├── env.py             # Alembic database configuration
│   └── versions/          # Ordered database schema revisions
├── pyproject.toml         # Project metadata and direct dependencies
├── uv.lock                # Reproducible dependency lockfile
├── alembic.ini            # Alembic configuration
├── compose.yaml           # Local PostgreSQL service
├── Dockerfile             # Production application image
└── entrypoint.sh          # Runs migrations, syncs updates, then starts Gunicorn
```

The best starting points are [`detectiveboard/blueprints/`](detectiveboard/blueprints/) for server behavior and API routes, [`detectiveboard/services/`](detectiveboard/services/) for SQLAlchemy queries and business logic, [`static/js/board.js`](static/js/board.js) and [`static/js/board/`](static/js/board/) for board interactions, and [`templates/index.html`](templates/index.html) with [`static/css/style.css`](static/css/style.css) for the board UI.

## Local development

### Prerequisites

- [Python 3.13](https://www.python.org/downloads/)
- [`uv`](https://docs.astral.sh/uv/getting-started/installation/)
- Docker with Docker Compose (recommended), or an accessible PostgreSQL server

All Python package installation and command execution in this repository uses `uv`.

### 1. Install dependencies

```bash
uv sync --frozen
```

`uv` creates and manages the local `.venv` automatically.

### 2. Configure the environment

Copy the checked-in example and replace the development secret:

```bash
cp .env.example .env
uv run python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Paste the generated value into `SECRET_KEY` in `.env`. The default database settings work with the provided Compose service:

```dotenv
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_USER=postgres
DATABASE_PASSWORD=postgres
DATABASE_NAME=postgres
SECRET_KEY=replace-with-a-long-random-value
```

Optional settings:

| Variable | Default | Purpose |
| --- | --- | --- |
| `COOKIE_SECURE` | _(unset — uses `request.is_secure`)_ | Override the `Secure` attribute on the `detectiveboard_session` cookie (`true`/`false`) |
| `UPLOAD_FOLDER` | `static/uploads` | Filesystem location for uploaded card images (served at `/static/uploads/<filename>`) |
| `TRUSTED_PROXY_HOPS` | `1` | Number of trusted reverse-proxy hops for `X-Forwarded-For` (`ProxyFix`); set `0` if not behind a proxy |
| `RATE_LIMIT_AUTH` | `5 per minute` | Per-IP limit applied to login and registration |
| `RATE_LIMIT_FEEDBACK` | `5 per hour` | Per-IP limit applied to in-app feedback submissions |
| `RATE_LIMIT_STORAGE_URI` | `memory://` | Flask-Limiter backend; use a shared backend for multiple workers |
| `REDIS_URL` | _(unset)_ | Optional Redis URL enabling both the Socket.IO message queue and Redis-backed realtime session/presence state (requires `redis` package) |
| `CORS_ALLOWED_ORIGINS` | `SITE_URL` | Comma-separated allowed origins for Socket.IO (or `*`; localhost origins are added automatically in debug mode) |
| `SITE_URL` | `https://detectiveboard.it.com` | Canonical public origin for SEO tags, sitemap, `robots.txt`, and default Socket.IO CORS origin |
| `GITHUB_TOKEN` | _(unset)_ | Optional GitHub fine-grained PAT (`Issues: Read and write`) for in-app bug reports and feature requests |
| `GITHUB_REPO` | `mrosati84/DetectiveBoard` | Target `owner/repo` for GitHub issue creation |
| `MAX_BOARDS_PER_USER` | `50` | Maximum number of boards owned per user |
| `MAX_CARDS_PER_BOARD` | `200` | Maximum number of cards allowed on a board |
| `MAX_NOTES_PER_BOARD` | `200` | Maximum number of notes allowed on a board |

Never commit `.env`; it is already excluded by `.gitignore`.

### 3. Start PostgreSQL

```bash
docker compose up -d db
docker compose ps
```

If you use an existing PostgreSQL instance instead, update the five `DATABASE_*` values in `.env` and skip this step.

### 4. Apply migrations

```bash
uv run alembic upgrade head
```

### 5. Run the app

```bash
uv run flask --app app run --debug
```

Open <http://127.0.0.1:5000>, register an account, and create your first board. The health endpoint is available at <http://127.0.0.1:5000/health>.

### Stop local services

```bash
docker compose down
```

Add `--volumes` if you also want to delete the local PostgreSQL data volume.

## Common commands

| Task | Command |
| --- | --- |
| Sync exactly from the lockfile | `uv sync --frozen` |
| Run the development server | `uv run flask --app app run --debug` |
| Run the test suite | `uv run pytest` |
| Run the linter | `uv run ruff check .` |
| Run the type checker | `uv run basedpyright` |
| Apply all migrations | `uv run alembic upgrade head` |
| Create an autogenerated migration | `uv run alembic revision --autogenerate -m "describe change"` |
| Inspect migration state | `uv run alembic current` |
| Sync published product updates | `uv run python -m detectiveboard.sync_updates` |
| Start the local database | `docker compose up -d db` |
| Follow database logs | `docker compose logs -f db` |

## Database changes

Schema changes must be represented by Alembic revisions rather than applied manually. After changing the model/schema expectations:

```bash
uv run alembic revision --autogenerate -m "add example field"
uv run alembic upgrade head
```

Review every generated migration in `migrations/versions/` before committing it, including its downgrade path.

## Container deployment

The `Dockerfile` builds the application with a pinned `uv` image (`0.13.5`, using `pyproject.toml` + `uv.lock`) and runs as a non-root `appuser` (UID `1000` / GID `1000`) on port `8080`. At container startup, `entrypoint.sh` applies pending migrations (`alembic upgrade head`), syncs published product updates (`python -m detectiveboard.sync_updates`), and launches a single Gunicorn `GeventWebSocketWorker` (`--workers 1`). A deployment must provide:

- all required `DATABASE_*` variables and `SECRET_KEY`;
- a reachable PostgreSQL database;
- `TRUSTED_PROXY_HOPS` matching the number of reverse proxies in front of the app (defaults to `1`, set `0` if exposed directly); and
- persistent storage mounted at `/mnt/uploads` (or `UPLOAD_FOLDER` pointed at durable storage) if uploaded images must survive restarts. Because the container runs as `appuser` (`1000:1000`), ensure any mounted volume (e.g. a Railway volume at `/mnt/uploads`) is writable by UID/GID `1000:1000` — otherwise `entrypoint.sh` logs a startup warning and image uploads will fail until volume ownership is updated.

For example, after building the image:

```bash
docker build -t detectiveboard .
docker run --rm -p 8080:8080 --env-file .env detectiveboard
```

When the database runs on the host, remember that `DATABASE_HOST=localhost` inside a container refers to the container itself. Use a container-accessible database hostname instead.

### Realtime & horizontal scaling

By default, `entrypoint.sh` runs a **single** Gunicorn gevent-websocket worker (`--workers 1`). In this mode, realtime session/presence state (`InMemoryRealtimeStore`) and rate-limit counters (`memory://`) live in process-local memory, which handles many concurrent WebSocket connections on one process without needing Redis.

To scale horizontally across multiple workers or instances:

1. Add the Redis Python client: `uv add redis`.
2. Set `REDIS_URL` (for example `redis://redis:6379/0`). At startup, `create_app()` automatically configures both Flask-SocketIO's Redis message queue and `RedisRealtimeStore` so active sessions, board presence, and collaborator evictions are shared across workers. If `REDIS_URL` is set without `redis` installed, startup fails fast with an explicit error.
3. Set `RATE_LIMIT_STORAGE_URI` to Redis so Flask-Limiter shares counters across workers.
4. Enable sticky sessions (or WebSocket-only transport) at your reverse proxy / load balancer before increasing `--workers` or replica count.
5. Ensure uploaded images use shared durable storage (such as a mounted volume or object storage) across all instances.

## Security notes

- Use a long, unpredictable `SECRET_KEY`, especially outside local development.
- Session JWTs are stored in an `HttpOnly`, `SameSite=Lax` cookie (`detectiveboard_session`) and revoked server-side on `POST /api/auth/logout` (`revoked_tokens`). Socket.IO authenticates exclusively from this cookie.
- State-changing `/api/*` requests enforce CSRF protection via `Sec-Fetch-Site`, `Origin`, and `Referer` checks, and all responses include security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, HSTS over HTTPS) plus a strict `Content-Security-Policy` (`script-src` without `'unsafe-inline'`).
- Ephemeral Socket.IO cursor and drag events are rate-limited server-side.
- Shared board URLs grant read-only access to anyone who has the token; revoke sharing when it is no longer needed.
- Card uploads accept `.jpg`, `.jpeg`, and `.png` files and are limited to 1 MB by the application.
- The default in-memory rate-limit backend is suitable for local, single-process use. Configure a shared backend when deploying multiple processes or instances.

## Troubleshooting

### The app cannot connect to PostgreSQL

Confirm the database is healthy with `docker compose ps`, then compare its credentials and exposed port with `.env`. Apply migrations once connectivity is restored.

### The app exits because `SECRET_KEY` is missing

Create `.env` from `.env.example` and set `SECRET_KEY` to a non-empty random value before running any command that imports `app.py`.

### Uploaded images disappear after a deployment

Set `UPLOAD_FOLDER` to durable storage for a host deployment. The provided production container expects a persistent volume at `/mnt/uploads` and exposes it to Flask through `static/uploads`.
