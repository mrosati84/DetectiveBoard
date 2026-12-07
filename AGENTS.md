# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

All package management and script execution **must** use `uv`:

```bash
# Install dependencies
uv sync

# Run the development server
uv run flask --app app run --debug

# Run the test suite
uv run pytest

# Run the linter
uv run ruff check .

# Run the type checker
uv run basedpyright

# Run Alembic migrations
uv run alembic upgrade head

# Generate a new migration
uv run alembic revision --autogenerate -m "description"
```

## Branching

Always work on a branch — **never commit directly to `main`**.

Branch names **must** follow the format `<what>/<topic>`:

- **`<what>`**: the kind of work — e.g. `feature`, `fix`, `chore`, `refactor`, `docs`, `test`.
- **`<topic>`**: a lowercase, hyphen-separated slug describing what the branch is about.

Examples: `feature/card-image-upload`, `fix/duplicate-connections`, `chore/update-dependencies`.

## Commit Messages

Every commit message **must** follow the format `<action>(<what>): <message>`:

- **`<action>`**: lowercase verb describing the kind of change — `add`, `fix`, `update`, `remove`, `refactor`, `docs`, `test`, `chore`.
- **`<what>`**: the affected area, file, or module (e.g. `cards`, `auth`, `models.py`, `static/js`, `migrations`).
- **`<message>`**: short imperative summary, lowercase, no trailing period.

Examples:

```
add(agents.md): add AGENTS.md file based on CLAUDE.md
fix(connections): prevent duplicate yarn between the same cards
refactor(services): move board queries out of blueprints
```

## Project Overview

DetectiveBoard is a Flask web app that renders an interactive cork board where authenticated users can pin evidence cards and notes and connect them with red yarn (investigator-style). It supports:

- **Authentication**: Username/password registration and login backed by Werkzeug password hashing and JWT (`PyJWT`) stored in an `HttpOnly`, `SameSite=Lax` cookie (`detectiveboard_session`) with server-side token revocation (`POST /api/auth/logout` + `revoked_tokens`) and CSRF origin checks (`Origin`/`Referer`/`Sec-Fetch-Site`), keeping each user's boards private by default.
- **Board sharing**: Revocable, token-based read-only board links (`/share/<token>`).
- **Real-time collaboration**: Board owners can invite collaborators by username. Connected users synchronize board changes in real time over cookie-authenticated Socket.IO (`Flask-SocketIO`) with live presence indicators, remote cursors, and server-side rate-limited ephemeral drag/cursor broadcasts.
- **In-app notifications**: Notifications for collaborator invites/removals and newly published product updates.
- **Board export**: Client-side export of boards to PNG and PDF.
- **Updates & feedback**: Markdown-driven product updates/guides and an optional GitHub Issues-backed feedback/bug-report flow.

## Architecture

- **`app.py`**: Thin entry point: `from detectiveboard import create_app` then `app = create_app()`. Exposes the module-level `app` used by Flask and Gunicorn (`GeventWebSocketWorker`).
- **`detectiveboard/`**: Application package.
  - `__init__.py`: `create_app()` factory — loads config, applies `ProxyFix` (`TRUSTED_PROXY_HOPS`), initializes Flask-Limiter and Flask-SocketIO (with the realtime state store), registers blueprints, error handlers, CSRF origin checks on state-changing `/api/` routes, and HTTP security headers (including a strict CSP with `script-src` without `'unsafe-inline'`).
  - `config.py`: Environment-driven config (`load_config()`) and shared constants.
  - `extensions.py`: Flask extension singletons (`limiter`, `socketio`).
  - `database.py`: SQLAlchemy engine/session lifecycle (`db_session()`, `get_engine()`) and `row_to_dict()`.
  - `models.py`: SQLAlchemy declarative models (`Base`, `User`, `Board`, `Card`, `Connection`, `Note`, `BoardCollaborator`, `Notification`, `BroadcastedUpdate`, `RevokedToken`); no ORM relationships, DB-level cascades only.
  - `db.py`: Session-based ownership and collaborator access helpers (`board_belongs_to_user`, `card_belongs_to_user`, `note_belongs_to_user`, `user_can_access_board`).
  - `auth.py`: JWT creation/decoding, `HttpOnly` session cookie helpers (`detectiveboard_session`), server-side revocation checks, and the `require_auth` decorator.
  - `validation.py`: Centralized JSON request parsing (`json_body()`) and field validation helpers (`InvalidRequestError` → HTTP 400).
  - `errors.py`: App-level 400/404/413/429 handlers.
  - `realtime.py`: Cookie-authenticated Socket.IO event handlers, board room membership, presence, live cursors, server-side throttled ephemeral drag/cursor broadcasts, and post-commit REST mutation broadcasts.
  - `realtime_store.py`: Pluggable realtime session/presence backends (`InMemoryRealtimeStore` by default; `RedisRealtimeStore` when `REDIS_URL` is configured).
  - `updates.py` & `content.py`: Markdown product updates parser/sanitizer (`markdown`, `pyyaml`, `nh3`) and site content/SEO helpers.
  - `sync_updates.py`: Idempotent deploy-time CLI (`python -m detectiveboard.sync_updates`) that broadcasts newly published Markdown updates as user notifications.
  - `blueprints/`: Thin HTTP handlers (`pages`, `content`, `auth`, `boards`, `cards`, `notes`, `connections`, `share`, `collaborators`, `notifications`, `feedback`) that call services and shape responses. `pages` also serves uploaded images at `/static/uploads/<filename>` from `UPLOAD_FOLDER`.
  - `services/`: SQLAlchemy Core queries and business logic per resource (`accounts`, `boards`, `cards`, `notes`, `connections`, `share`, `collaborators`, `notifications`, `feedback`, `stacking`, `uploads`); takes an explicit `Session` and user id.
- **`tests/`**: pytest test suite (`uv run pytest`).
- **`templates/`**: Jinja2 templates (`base.html`, `site_base.html`, `home.html`, `index.html`, `shared.html`, `content/`, `seo/`, `partials/modals/`).
- **`static/`**: Plain CSS and native ES modules (`type="module"`; no preprocessors, no build step, no global namespace pollution, no inline `onclick` handlers).
  - `static/css/style.css` is a manifest importing modular stylesheets (`base.css`, `board.css`, `items.css`, `header.css`, `menu-toolbar.css`, `modals.css`, `realtime.css`, `responsive.css`), alongside `home.css`, `content.css`, and `fonts.css`.
  - `static/js/board.js` and modular ES files under `static/js/board/` (`state.js`, `yarn.js`, `cards.js`, `notes.js`, `drag.js`, `selection.js`, `stacking.js`, `modals.js`, `notifications.js`, `realtime-sync.js`).
  - Feature modules: `viewport.js` (pan/zoom), `realtime.js` (Socket.IO client), `export.js` (PNG/PDF export), `home.js`, `shared.js`, plus vendored client libraries in `static/js/vendor/`.
  - Uploaded card images default to `static/uploads/` (or `UPLOAD_FOLDER` when overridden).
- **`content/updates/`**: Markdown release notes and product updates.
- **`assets/`**: Contains `cork_background.jpg` and logo SVG, served via `/assets/<filename>`.
- **`.env`**: Required at project root. Must define DB connection vars and `SECRET_KEY` (see below).

## Stack Constraints

- **Python 3.13**, managed with `uv`.
- **Flask** + **Flask-SocketIO** (`gevent` / `gevent-websocket`) serve HTML pages, REST API endpoints, and real-time WebSocket events.
- **Plain CSS and JS** — native ES modules (`type="module"`) and modular CSS `@import`s; no TypeScript, no bundlers, no preprocessors.
- **PostgreSQL** at `localhost:5432`. Default credentials: user `postgres`, password `postgres`, database `postgres`. All values must come from environment variables loaded via `python-dotenv`.
- **Alembic** for all database schema migrations.

## Environment Variables

The app uses `python-dotenv` to load a `.env` file from the project root.

Required variables:

```
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_USER=postgres
DATABASE_PASSWORD=postgres
DATABASE_NAME=postgres
SECRET_KEY=<long random value>
```

`SECRET_KEY` is used for JWT signing and must be set (use a long, random secret in production; any value for local dev).

Optional variables (see `.env.example` for defaults):

- `COOKIE_SECURE`: Override the `Secure` attribute on the `detectiveboard_session` cookie (`true`/`false`; defaults to `request.is_secure` when unset).
- `UPLOAD_FOLDER`: Filesystem directory for uploaded card images (default: `static/uploads`).
- `TRUSTED_PROXY_HOPS`: Number of trusted reverse-proxy hops for `X-Forwarded-For` via `ProxyFix` (default: `1`; set `0` to disable).
- `REDIS_URL`: Redis URL for multi-worker scaling; configures both the Socket.IO Redis message queue and `RedisRealtimeStore` (requires `redis` package; unset uses in-memory state).
- `CORS_ALLOWED_ORIGINS`: Comma-separated allowed origins for Socket.IO (or `*`; defaults to `SITE_URL`, plus localhost in debug mode).
- `SITE_URL`: Canonical public origin used for SEO tags, sitemap, `robots.txt`, and default Socket.IO CORS origin (default: `https://detectiveboard.it.com`).
- `RATE_LIMIT_AUTH`: Per-IP limit for login/registration (default: `5 per minute`).
- `RATE_LIMIT_FEEDBACK`: Per-IP limit for feedback submissions (default: `5 per hour`).
- `RATE_LIMIT_STORAGE_URI`: Flask-Limiter storage backend (default: `memory://`; use Redis for multi-worker deployments).
- `GITHUB_TOKEN` / `GITHUB_REPO`: Optional GitHub fine-grained PAT and `owner/repo` target for in-app bug reports and feature requests.
- `MAX_BOARDS_PER_USER`: Maximum number of boards owned per user (default: `50`).
- `MAX_CARDS_PER_BOARD`: Maximum number of cards allowed per board (default: `200`).
- `MAX_NOTES_PER_BOARD`: Maximum number of notes allowed per board (default: `200`).

## Key UI Behavior

- The cork board fills 100% width and height (`background-size: cover`) with interactive pan and zoom (`viewport.js`).
- The left-side menu (show/hide toggle) manages owned and collaborative boards (load, create, rename, delete).
- The bottom toolbar (always visible) creates cards/notes, connects/disconnects selected cards, and opens sharing, collaborator, and export controls.
- Cards and notes support: drag to reposition (including multi-select drag with Shift), click to select, z-index stacking, delete selected with Del (browser `confirm`), and connecting/disconnecting card pairs via toolbar buttons.
- Red yarn connections are drawn as SVG cubic Bézier curves that sag downward to simulate gravity — not straight lines.
- Real-time collaboration over Socket.IO syncs board mutations, active collaborator presence, and live cursors across connected clients.
- Card images are uploaded (jpeg/png, max 1 MB), stored in `UPLOAD_FOLDER` (default `static/uploads/`), and served at `/static/uploads/<filename>`.

