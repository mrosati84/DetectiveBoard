"""Tests for the /llms.txt endpoint served for AI crawlers and agents."""

from pathlib import Path
from typing import cast

import pytest
from flask.testing import FlaskClient

from app import app
from detectiveboard.content import ContentPage, indexable_pages
from detectiveboard.updates import UpdatePost

SITE_URL: str = cast("str", app.config["SITE_URL"])


def test_llms_txt_status_mimetype_and_header(client: FlaskClient) -> None:
    resp = client.get("/llms.txt")
    assert resp.status_code == 200
    assert resp.mimetype == "text/plain"
    body = resp.get_data(as_text=True)
    assert body.startswith("# DetectiveBoard\n")
    assert "\n> " in body


def test_llms_txt_contains_factual_features_pricing_and_privacy(
    client: FlaskClient,
) -> None:
    body = client.get("/llms.txt").get_data(as_text=True)
    lower = body.lower()

    # Standard llms.txt sections
    assert "## Core Features" in body
    assert "## Use Cases" in body
    assert "## Pricing & Privacy" in body
    assert "## Pages" in body

    # Core features
    assert "cork board" in lower
    assert "red yarn" in lower or "red string" in lower
    assert "evidence cards" in lower
    assert "sticky notes" in lower
    assert "hand-drawn board symbols" in lower
    assert "resizable" in lower
    assert "real-time collaboration" in lower
    assert "live cursors" in lower
    assert "read-only share links" in lower
    assert "png" in lower and "pdf" in lower and "svg" in lower

    # Pricing & privacy accuracy
    assert "free" in lower
    assert "no ads" in lower
    assert "no tracking cookies" in lower
    assert "httponly" in lower
    assert "anonymous" in lower and "aggregate" in lower


def test_llms_txt_includes_every_indexable_page(client: FlaskClient) -> None:
    body = client.get("/llms.txt").get_data(as_text=True)
    pages = indexable_pages()
    assert pages

    has_updates = any(isinstance(page, UpdatePost) for page in pages)
    if has_updates:
        assert "## Updates" in body

    for page in pages:
        canonical = f"{SITE_URL}{page.path}"
        label = page.name if isinstance(page, ContentPage) else page.title
        assert f"- [{label}]({canonical}): {page.summary}" in body


def test_llms_txt_respects_custom_updates_dir(
    client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Empty updates dir should omit the Updates section cleanly
    monkeypatch.setitem(app.config, "UPDATES_DIR", tmp_path)
    body_empty = client.get("/llms.txt").get_data(as_text=True)
    assert "## Pages" in body_empty
    assert "## Updates" not in body_empty

    # Adding a published update includes it under ## Updates
    (tmp_path / "2026-12-10-test-release.md").write_text(
        "---\n"
        "title: Test Release\n"
        "date: 2026-12-10\n"
        "summary: A freshly published test update.\n"
        "draft: false\n"
        "---\n\n"
        "Body text.\n",
        encoding="utf-8",
    )
    # Draft update should not appear
    (tmp_path / "2026-12-11-secret-draft.md").write_text(
        "---\n"
        "title: Secret Draft\n"
        "date: 2026-12-11\n"
        "summary: Should not be listed.\n"
        "draft: true\n"
        "---\n\n"
        "Draft body.\n",
        encoding="utf-8",
    )

    body_with_post = client.get("/llms.txt").get_data(as_text=True)
    assert "## Updates" in body_with_post
    assert (
        f"- [Test Release]({SITE_URL}/updates/test-release): "
        "A freshly published test update."
    ) in body_with_post
    assert "Secret Draft" not in body_with_post
