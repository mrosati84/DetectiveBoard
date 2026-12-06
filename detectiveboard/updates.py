"""Markdown-backed product updates loader and safe HTML renderer.

Update posts live in ``content/updates/`` as ``YYYY-MM-DD-slug.md`` files with
YAML frontmatter:

.. code-block:: markdown

    ---
    title: Real-time multi-user collaboration
    date: 2026-12-06
    summary: Invite collaborators and edit detective boards together live.
    tag: Feature
    notify: true
    draft: false
    ---

    Markdown body...
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import markdown
import nh3
import yaml
from markupsafe import Markup

from detectiveboard.config import BASE_DIR

DEFAULT_UPDATES_DIR = BASE_DIR / "content" / "updates"

_FILENAME_DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-(?P<slug>.+)$")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_FRONTMATTER_RE = re.compile(
    r"\A---[ \t]*\r?\n(?P<frontmatter>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(?P<body>.*)\Z",
    re.DOTALL,
)

_ALLOWED_TAGS: set[str] = {
    "a",
    "blockquote",
    "br",
    "code",
    "del",
    "div",
    "em",
    "figcaption",
    "figure",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "img",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "span",
    "strong",
    "sub",
    "sup",
    "table",
    "tbody",
    "td",
    "th",
    "thead",
    "tr",
    "ul",
}

_ALLOWED_ATTRIBUTES: dict[str, set[str]] = {
    "a": {"href", "title"},
    "code": {"class"},
    "img": {"src", "alt", "title", "width", "height", "loading"},
    "td": {"align"},
    "th": {"align"},
}


@dataclass(frozen=True)
class UpdatePost:
    """A single parsed product update post."""

    slug: str
    title: str
    date: date
    summary: str
    body_html: Markup
    tag: str | None = None
    notify: bool = True
    draft: bool = False

    @property
    def path(self) -> str:
        return f"/updates/{self.slug}"

    @property
    def name(self) -> str:
        """Breadcrumb-compatible label."""
        return self.title

    @property
    def published(self) -> date:
        return self.date

    @property
    def updated(self) -> date:
        return self.date


def render_markdown_safe(source: str) -> Markup:
    """Render Markdown to sanitized HTML safe for direct template output."""
    raw_html = markdown.markdown(
        source,
        extensions=["fenced_code", "tables", "sane_lists", "smarty"],
    )
    cleaned = nh3.clean(
        raw_html,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRIBUTES,
        link_rel="noopener noreferrer",
    )
    return Markup(cleaned)


def _derive_slug_from_filename(file_path: Path) -> str:
    stem = file_path.stem
    match = _FILENAME_DATE_PREFIX_RE.match(stem)
    return match.group("slug") if match else stem


def _parse_date(value: object, file_path: Path) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(
                f"Invalid 'date' in {file_path.name}: {value!r} (expected YYYY-MM-DD)"
            ) from exc
    raise ValueError(
        f"Missing or invalid 'date' in {file_path.name}: {value!r}"
    )


def _parse_bool(value: object, *, field: str, default: bool, file_path: Path) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ValueError(
        f"Invalid boolean '{field}' in {file_path.name}: {value!r}"
    )


def parse_update_file(file_path: Path) -> UpdatePost:
    """Parse a Markdown file with YAML frontmatter into an ``UpdatePost``."""
    raw_text = file_path.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(raw_text)
    if match is None:
        raise ValueError(
            f"Missing YAML frontmatter delimiters in {file_path.name}"
        )

    frontmatter_raw = yaml.safe_load(match.group("frontmatter"))
    if not isinstance(frontmatter_raw, dict):
        raise ValueError(
            f"Frontmatter must be a YAML mapping in {file_path.name}"
        )

    title_raw = frontmatter_raw.get("title")
    if not isinstance(title_raw, str) or not title_raw.strip():
        raise ValueError(f"Missing or empty 'title' in {file_path.name}")
    title = title_raw.strip()

    summary_raw = frontmatter_raw.get("summary")
    if not isinstance(summary_raw, str) or not summary_raw.strip():
        raise ValueError(f"Missing or empty 'summary' in {file_path.name}")
    summary = summary_raw.strip()

    post_date = _parse_date(frontmatter_raw.get("date"), file_path)

    slug_override = frontmatter_raw.get("slug")
    if slug_override is not None:
        if not isinstance(slug_override, str) or not slug_override.strip():
            raise ValueError(f"Invalid 'slug' override in {file_path.name}")
        slug = slug_override.strip()
    else:
        slug = _derive_slug_from_filename(file_path)

    if not _SLUG_RE.match(slug):
        raise ValueError(
            f"Invalid slug {slug!r} in {file_path.name} "
            "(must be lowercase letters, digits, and single hyphens)"
        )

    tag_raw = frontmatter_raw.get("tag")
    tag: str | None = None
    if tag_raw is not None:
        if not isinstance(tag_raw, str):
            raise ValueError(f"Invalid 'tag' in {file_path.name}: {tag_raw!r}")
        stripped = tag_raw.strip()
        tag = stripped or None

    notify = _parse_bool(
        frontmatter_raw.get("notify"),
        field="notify",
        default=True,
        file_path=file_path,
    )
    draft = _parse_bool(
        frontmatter_raw.get("draft"),
        field="draft",
        default=False,
        file_path=file_path,
    )

    body_html = render_markdown_safe(match.group("body"))

    return UpdatePost(
        slug=slug,
        title=title,
        date=post_date,
        summary=summary,
        body_html=body_html,
        tag=tag,
        notify=notify,
        draft=draft,
    )


def load_updates(
    updates_dir: Path | str | None = None,
    *,
    include_drafts: bool = False,
) -> list[UpdatePost]:
    """Load all update posts from ``updates_dir``, newest first."""
    directory = Path(updates_dir) if updates_dir is not None else DEFAULT_UPDATES_DIR
    if not directory.is_dir():
        return []

    posts: list[UpdatePost] = []
    seen_slugs: set[str] = set()
    for file_path in sorted(directory.glob("*.md")):
        post = parse_update_file(file_path)
        if post.slug in seen_slugs:
            raise ValueError(f"Duplicate update slug {post.slug!r} in {directory}")
        seen_slugs.add(post.slug)
        if include_drafts or not post.draft:
            posts.append(post)

    posts.sort(key=lambda p: (p.date, p.slug), reverse=True)
    return posts


def get_update_by_slug(
    slug: str,
    updates_dir: Path | str | None = None,
    *,
    include_drafts: bool = False,
) -> UpdatePost | None:
    """Return the update post with ``slug`` or ``None`` if missing/draft."""
    for post in load_updates(updates_dir, include_drafts=include_drafts):
        if post.slug == slug:
            return post
    return None
