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

DetectiveBoard is a local-only Flask web app that renders an interactive cork board where users can pin cards and connect them with red yarn (investigator-style). It is **not collaborative** and requires no authentication.

## Architecture

- **`app.py`**: Thin entry point: `from detectiveboard import create_app` then `app = create_app()`. Exposes the module-level `app` used by Flask and Gunicorn.
- **`detectiveboard/`**: Application package.
  - `__init__.py`: `create_app()` factory — loads config, initializes the limiter, registers blueprints and error handlers.
  - `config.py`: environment-driven config and shared constants.
  - `extensions.py`: Flask extension singletons (the rate limiter).
  - `database.py`: SQLAlchemy engine/session lifecycle (`db_session()`, `get_engine()`) and `row_to_dict()`.
  - `models.py`: SQLAlchemy declarative models (`Base`, `User`, `Board`, `Card`, `Connection`, `Note`); no ORM relationships, DB-level cascades only.
  - `db.py`: Session-based ownership helpers (`board_belongs_to_user`, `card_belongs_to_user`, `note_belongs_to_user`).
  - `auth.py`: JWT creation, the `require_auth` decorator, and the JSON body helper.
  - `errors.py`: app-level 404/413/429 handlers.
  - `blueprints/`: thin HTTP handlers (pages, auth, boards, cards, notes, connections, share) that call services and shape responses.
  - `services/`: SQLAlchemy Core queries and business logic per resource; takes an explicit `Session` and user id.
- **`tests/`**: pytest characterization suite (`uv run pytest`).
- **`templates/`**: Jinja2 templates. `base.html` is the base layout; `index.html` extends it.
- **`static/`**: Plain CSS and JS (no preprocessors, no build step). Uploaded card images go to `static/uploads/`.
- **`assets/`**: Contains `cork_background.jpg`, used as the board background via Flask's static serving.
- **`.env`**: Required at project root. Must define DB connection vars (see below).

## Stack Constraints

- **Python 3.13**, managed with `uv`.
- **Flask** serves both HTML pages and REST API endpoints.
- **Plain CSS and JS** — no TypeScript, no bundlers, no preprocessors.
- **PostgreSQL** at `localhost:5432`. Default credentials: user `postgres`, password `postgres`, database `postgres`. All values must come from environment variables loaded via `python-dotenv`.
- **Alembic** for all database schema migrations.

## Environment Variables

The app uses `python-dotenv` to load a `.env` file from the project root. Required variables:

```
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_USER=postgres
DATABASE_PASSWORD=postgres
DATABASE_NAME=postgres
SECRET_KEY=<long random value>
```

`SECRET_KEY` is used for JWT signing and must be set (use a long, random secret in production; any value for local dev).

## Key UI Behavior

- The cork board fills 100% width and height (`background-size: cover`).
- The left-side menu (show/hide toggle) manages board CRUD (load, create, delete).
- The bottom toolbar (always visible) creates board elements.
- Cards support: drag to reposition, click to select (multi-select with Shift), delete selected with Del (browser `confirm`), and connecting/disconnecting pairs via toolbar buttons.
- Red yarn connections are drawn as SVG cubic Bézier curves that sag downward to simulate gravity — not straight lines.
- Card images are uploaded (jpeg/png, max 1 MB) and saved to `static/uploads/`.

