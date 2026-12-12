"""Static, indexable marketing pages (templates landing page and guides).

Routes are generated from ``detectiveboard.content.CONTENT_PAGES`` so that the
same list feeds both routing and the sitemap.
"""

from collections.abc import Callable
from pathlib import Path
from typing import cast

from flask import Blueprint, current_app, render_template, url_for

from detectiveboard.content import (
    CONTENT_PAGES,
    HOME_PAGE,
    UPDATES_INDEX_PAGE,
    ContentPage,
    guides,
    page_for,
)
from detectiveboard.demo_boards import get_demo_board_payload
from detectiveboard.updates import get_update_by_slug, load_updates

bp = Blueprint("content", __name__)


def _configured_updates_dir() -> Path | str | None:
    return cast("Path | str | None", current_app.config.get("UPDATES_DIR"))


def breadcrumbs_for(page: ContentPage) -> list[ContentPage]:
    """Trail from the homepage down to ``page`` (inclusive)."""
    trail = [HOME_PAGE]
    if page.kind == "guide":
        trail.append(page_for("content.guides_index"))
    trail.append(page)
    return trail


def _make_view(page: ContentPage) -> Callable[[], str]:
    def view() -> str:
        return render_template(
            page.template,
            page=page,
            breadcrumbs=breadcrumbs_for(page),
            guides=guides(),
        )

    return view


for _page in CONTENT_PAGES:
    _blueprint_name, _, _view_name = _page.endpoint.partition(".")
    assert _blueprint_name == bp.name, _page.endpoint
    bp.add_url_rule(_page.path, endpoint=_view_name, view_func=_make_view(_page))


@bp.route("/updates/")
def updates_index() -> str:
    updates = load_updates(_configured_updates_dir(), include_drafts=False)
    return render_template(
        UPDATES_INDEX_PAGE.template,
        page=UPDATES_INDEX_PAGE,
        breadcrumbs=[HOME_PAGE, UPDATES_INDEX_PAGE],
        updates=updates,
    )


@bp.route("/updates/<slug>")
def update_detail(slug: str) -> str | tuple[str, int]:
    post = get_update_by_slug(slug, _configured_updates_dir(), include_drafts=False)
    if post is None:
        return (
            render_template(
                "404.html",
                page_title="Update not found",
                page_message="This update could not be found.",
            ),
            404,
        )
    return render_template(
        "content/update_detail.html",
        page=post,
        post=post,
        breadcrumbs=[HOME_PAGE, UPDATES_INDEX_PAGE, post],
    )


@bp.route("/demo/<slug>")
def demo_board(slug: str) -> str | tuple[str, int]:
    board_payload = get_demo_board_payload(slug)
    if board_payload is None:
        return (
            render_template(
                "404.html",
                page_title="Demo board not found",
                page_message="This demo board could not be found.",
            ),
            404,
        )
    board_meta = cast("dict[str, object]", board_payload["board"])
    return render_template(
        "shared.html",
        token="",
        board_data_url=url_for("share.get_demo_board", slug=slug),
        is_demo=True,
        demo_slug=slug,
        demo_name=cast("str", board_meta["name"]),
    )
