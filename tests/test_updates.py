"""Tests for the Markdown-backed public /updates/ section, navigation, and SEO."""

from __future__ import annotations

import json
import re
import textwrap
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import cast

import pytest
from flask.testing import FlaskClient

from app import app
from detectiveboard.updates import (
    get_update_by_slug,
    load_updates,
    parse_update_file,
    render_markdown_safe,
)

SITE_URL: str = cast("str", app.config["SITE_URL"])
SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def _write_post(
    directory: Path,
    filename: str,
    frontmatter: str,
    body: str = "Hello **world**.\n",
) -> Path:
    path = directory / filename
    cleaned_fm = textwrap.dedent(frontmatter).strip()
    path.write_text(f"---\n{cleaned_fm}\n---\n\n{body}", encoding="utf-8")
    return path


def _ld_json(html: str) -> dict[str, object]:
    blocks = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL
    )
    assert blocks, "expected JSON-LD script block"
    return cast("dict[str, object]", json.loads(blocks[0]))


def _graph_node(html: str, node_type: str) -> dict[str, object]:
    graph = cast("list[dict[str, object]]", _ld_json(html)["@graph"])
    return next(node for node in graph if node["@type"] == node_type)


@pytest.fixture
def isolated_updates_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the Flask app at a temporary updates directory for the test."""
    updates_dir = tmp_path / "updates"
    updates_dir.mkdir()
    monkeypatch.setitem(app.config, "UPDATES_DIR", updates_dir)
    return updates_dir


# --------------------------------------------------------------------------- #
# Markdown Loader & Frontmatter Parsing
# --------------------------------------------------------------------------- #


def test_parse_update_file_defaults_and_filename_slug(tmp_path: Path) -> None:
    file_path = _write_post(
        tmp_path,
        "2026-12-01-new-pins.md",
        """
        title: New Pin Colors
        date: 2026-12-01
        summary: Pin cards with fresh colors and styles.
        """,
        body="## Highlights\n\n- Red pins\n- Blue pins\n",
    )

    post = parse_update_file(file_path)
    assert post.slug == "new-pins"
    assert post.path == "/updates/new-pins"
    assert post.title == "New Pin Colors"
    assert post.date == date(2026, 12, 1)
    assert post.summary == "Pin cards with fresh colors and styles."
    assert post.tag is None
    assert post.notify is True
    assert post.draft is False
    assert "<h2>Highlights</h2>" in str(post.body_html)
    assert "<li>Red pins</li>" in str(post.body_html)


def test_parse_update_file_slug_override_and_optional_flags(tmp_path: Path) -> None:
    file_path = _write_post(
        tmp_path,
        "2026-12-02-original-name.md",
        """
        title: Quiet Polish
        date: 2026-12-02
        summary: Small bug fixes across the board.
        slug: custom-slug
        tag: Fix
        notify: false
        draft: true
        """,
    )

    post = parse_update_file(file_path)
    assert post.slug == "custom-slug"
    assert post.tag == "Fix"
    assert post.notify is False
    assert post.draft is True


def test_parse_update_file_rejects_invalid_frontmatter(tmp_path: Path) -> None:
    bad_file = tmp_path / "2026-12-01-bad.md"
    bad_file.write_text("No frontmatter here", encoding="utf-8")
    with pytest.raises(ValueError, match="frontmatter"):
        parse_update_file(bad_file)

    missing_summary = _write_post(
        tmp_path,
        "2026-12-01-missing-summary.md",
        "title: Only Title\ndate: 2026-12-01",
    )
    with pytest.raises(ValueError, match="summary"):
        parse_update_file(missing_summary)

    bad_slug = _write_post(
        tmp_path,
        "2026-12-01-bad-slug.md",
        "title: Bad\ndate: 2026-12-01\nsummary: Desc\nslug: Has Spaces!",
    )
    with pytest.raises(ValueError, match="slug"):
        parse_update_file(bad_slug)


def test_load_updates_orders_reverse_chronologically_and_excludes_drafts(
    tmp_path: Path,
) -> None:
    _write_post(
        tmp_path,
        "2026-11-01-older.md",
        "title: Older\ndate: 2026-11-01\nsummary: First post.",
    )
    _write_post(
        tmp_path,
        "2026-12-05-newer.md",
        "title: Newer\ndate: 2026-12-05\nsummary: Latest post.",
    )
    _write_post(
        tmp_path,
        "2026-12-06-secret.md",
        "title: Secret Draft\ndate: 2026-12-06\nsummary: Not ready.\ndraft: true",
    )

    published = load_updates(tmp_path)
    assert [p.slug for p in published] == ["newer", "older"]

    all_posts = load_updates(tmp_path, include_drafts=True)
    assert [p.slug for p in all_posts] == ["secret", "newer", "older"]

    assert get_update_by_slug("secret", tmp_path) is None
    assert get_update_by_slug("secret", tmp_path, include_drafts=True) is not None


def test_load_updates_raises_on_duplicate_slug(tmp_path: Path) -> None:
    _write_post(
        tmp_path,
        "2026-12-01-same.md",
        "title: One\ndate: 2026-12-01\nsummary: First.",
    )
    _write_post(
        tmp_path,
        "2026-12-02-other.md",
        "title: Two\ndate: 2026-12-02\nsummary: Second.\nslug: same",
    )
    with pytest.raises(ValueError, match="Duplicate update slug"):
        load_updates(tmp_path)


def test_load_updates_missing_directory_returns_empty(tmp_path: Path) -> None:
    assert load_updates(tmp_path / "does-not-exist") == []


def test_render_markdown_safe_strips_dangerous_html() -> None:
    rendered = str(
        render_markdown_safe(
            'Safe **bold** [link](https://example.com) '
            '![demo](/static/img/updates/demo.png)\n\n'
            '<script>alert(1)</script>\n'
            '<a href="javascript:alert(1)" onclick="evil()">bad</a>'
        )
    )
    assert "<strong>bold</strong>" in rendered
    assert 'href="https://example.com"' in rendered
    assert 'src="/static/img/updates/demo.png"' in rendered
    assert "<script" not in rendered
    assert "javascript:" not in rendered
    assert "onclick" not in rendered


# --------------------------------------------------------------------------- #
# Routes, Templates, SEO & Sitemap
# --------------------------------------------------------------------------- #


def test_updates_index_empty_state(
    client: FlaskClient, isolated_updates_dir: Path
) -> None:
    resp = client.get("/updates/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "No updates yet" in html
    assert f'<link rel="canonical" href="{SITE_URL}/updates/">' in html
    assert '<meta name="robots" content="index, follow' in html


def test_updates_index_lists_published_newest_first_and_hides_drafts(
    client: FlaskClient, isolated_updates_dir: Path
) -> None:
    _write_post(
        isolated_updates_dir,
        "2026-11-10-first.md",
        "title: First Release\ndate: 2026-11-10\nsummary: Initial milestone.\ntag: Feature",
    )
    _write_post(
        isolated_updates_dir,
        "2026-12-06-second.md",
        "title: Second Release\ndate: 2026-12-06\nsummary: Faster yarn rendering.\ntag: Improvement",
    )
    _write_post(
        isolated_updates_dir,
        "2026-12-07-unreleased.md",
        "title: Unreleased Draft\ndate: 2026-12-07\nsummary: Hidden.\ndraft: true",
    )

    resp = client.get("/updates/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Second Release" in html
    assert "First Release" in html
    assert "Unreleased Draft" not in html
    assert html.index("Second Release") < html.index("First Release")
    assert 'href="/updates/second"' in html
    assert 'href="/updates/first"' in html
    assert "Improvement" in html
    assert "Feature" in html

    collection = _graph_node(html, "CollectionPage")
    assert collection["url"] == f"{SITE_URL}/updates/"


def test_update_detail_renders_article_breadcrumbs_json_ld_and_cta(
    client: FlaskClient, isolated_updates_dir: Path
) -> None:
    _write_post(
        isolated_updates_dir,
        "2026-12-06-red-string.md",
        """
        title: Smarter Red String
        date: 2026-12-06
        summary: Smoother curves and faster dragging for large boards.
        tag: Feature
        """,
        body="## What changed\n\nCards now stay **snappy** at scale.\n",
    )

    resp = client.get("/updates/red-string")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Smarter Red String" in html
    assert "Feature" in html
    assert "December 6, 2026" in html
    assert "<h2>What changed</h2>" in html
    assert "<strong>snappy</strong>" in html
    assert f'<link rel="canonical" href="{SITE_URL}/updates/red-string">' in html
    assert 'data-action="open-register-modal"' in html

    article = _graph_node(html, "Article")
    assert article["headline"] == "Smarter Red String"
    assert article["datePublished"] == "2026-12-06"
    assert article["dateModified"] == "2026-12-06"
    assert article["mainEntityOfPage"] == f"{SITE_URL}/updates/red-string"

    breadcrumbs = _graph_node(html, "BreadcrumbList")
    items = cast("list[dict[str, object]]", breadcrumbs["itemListElement"])
    assert [item["name"] for item in items] == [
        "Home",
        "Updates",
        "Smarter Red String",
    ]
    assert [item["item"] for item in items] == [
        f"{SITE_URL}/",
        f"{SITE_URL}/updates/",
        f"{SITE_URL}/updates/red-string",
    ]


def test_update_detail_returns_404_for_missing_or_draft(
    client: FlaskClient, isolated_updates_dir: Path
) -> None:
    _write_post(
        isolated_updates_dir,
        "2026-12-06-draft-post.md",
        "title: Hidden\ndate: 2026-12-06\nsummary: Draft.\ndraft: true",
    )

    for path in ("/updates/does-not-exist", "/updates/draft-post"):
        resp = client.get(path)
        assert resp.status_code == 404
        html = resp.get_data(as_text=True)
        assert '<meta name="robots" content="noindex, follow">' in html


def test_sitemap_includes_published_updates_with_lastmod_and_excludes_drafts(
    client: FlaskClient, isolated_updates_dir: Path
) -> None:
    _write_post(
        isolated_updates_dir,
        "2026-12-06-live-update.md",
        "title: Live\ndate: 2026-12-06\nsummary: Visible.",
    )
    _write_post(
        isolated_updates_dir,
        "2026-12-07-draft-update.md",
        "title: Draft\ndate: 2026-12-07\nsummary: Hidden.\ndraft: true",
    )

    root = ET.fromstring(client.get("/sitemap.xml").get_data())
    urls = {
        cast("str", url.findtext("sm:loc", default="", namespaces=SITEMAP_NS)): url.findtext(
            "sm:lastmod", default=None, namespaces=SITEMAP_NS
        )
        for url in root.findall("sm:url", SITEMAP_NS)
    }

    assert f"{SITE_URL}/updates/" in urls
    assert urls[f"{SITE_URL}/updates/"] == "2026-12-06"
    assert urls[f"{SITE_URL}/updates/live-update"] == "2026-12-06"
    assert f"{SITE_URL}/updates/draft-update" not in urls


# --------------------------------------------------------------------------- #
# Navigation Links
# --------------------------------------------------------------------------- #


def test_navigation_links_present_in_public_header_footer_and_board_header(
    client: FlaskClient,
) -> None:
    home_html = client.get("/").get_data(as_text=True)
    header = home_html.split("<header")[1].split("</header>")[0]
    footer = home_html.split("<footer")[1].split("</footer>")[0]
    assert 'href="/updates/">Updates</a>' in header
    assert 'href="/updates/">Updates</a>' in footer

    board_html = client.get("/board").get_data(as_text=True)
    board_header = board_html.split("<header")[1].split("</header>")[0]
    assert 'href="/updates/"' in board_header
    assert 'target="_blank"' in board_header
    assert 'rel="noopener noreferrer"' in board_header


def test_real_time_collaboration_update_end_to_end(client: FlaskClient) -> None:
    """Verify the first production update article end-to-end."""
    from detectiveboard.sync_updates import run_sync

    index_resp = client.get("/updates/")
    assert index_resp.status_code == 200
    index_html = index_resp.get_data(as_text=True)
    assert "Real-time multi-user collaboration" in index_html
    assert 'href="/updates/real-time-collaboration"' in index_html

    detail_resp = client.get("/updates/real-time-collaboration")
    assert detail_resp.status_code == 200
    detail_html = detail_resp.get_data(as_text=True)
    assert "Real-time multi-user collaboration" in detail_html
    assert "Collaborate" in detail_html
    assert "Live cursors" in detail_html
    assert "Real-time board sync" in detail_html
    assert "In-app notifications" in detail_html

    sitemap_xml = client.get("/sitemap.xml").get_data(as_text=True)
    assert f"<loc>{SITE_URL}/updates/real-time-collaboration</loc>" in sitemap_xml

    from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

    reg = client.post(
        "/api/auth/register",
        json={"username": "collab_reader_e2e", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)

    broadcasted = run_sync()
    assert "real-time-collaboration" in broadcasted
    assert run_sync() == []

    notifs_resp = client.get("/api/notifications", headers=auth_cookie_header(token))
    assert notifs_resp.status_code == 200
    items = cast("list[dict[str, object]]", notifs_resp.get_json()["notifications"])
    assert any(
        item["type"] == "update"
        and item["update_slug"] == "real-time-collaboration"
        and item["title"] == "Real-time multi-user collaboration"
        for item in items
    )


def test_collaborator_invites_spaces_bugfix_update_end_to_end(
    client: FlaskClient,
) -> None:
    """Verify the collaborator spaces bugfix update post and notification."""
    from detectiveboard.sync_updates import run_sync
    from tests.auth_helpers import auth_cookie_header, extract_auth_cookie

    slug = "collaborator-invites-with-spaces-fix"
    post = get_update_by_slug(slug)
    assert post is not None
    assert post.tag == "Fix"
    assert post.notify is True
    assert post.draft is False

    detail_resp = client.get(f"/updates/{slug}")
    assert detail_resp.status_code == 200
    detail_html = detail_resp.get_data(as_text=True)
    assert post.title in detail_html
    assert "Fix" in detail_html

    reg = client.post(
        "/api/auth/register",
        json={"username": "bugfix_reader_e2e", "password": "password123"},
    )
    assert reg.status_code == 201
    token = extract_auth_cookie(reg)

    broadcasted = run_sync()
    assert slug in broadcasted

    notifs_resp = client.get("/api/notifications", headers=auth_cookie_header(token))
    assert notifs_resp.status_code == 200
    items = cast("list[dict[str, object]]", notifs_resp.get_json()["notifications"])
    assert any(
        item["type"] == "update"
        and item["update_slug"] == slug
        and item["title"] == post.title
        for item in items
    )


