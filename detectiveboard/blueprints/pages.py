"""HTML pages and static asset serving."""

import hmac
from typing import cast

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from werkzeug.wrappers.response import Response as WerkzeugResponse

from detectiveboard.auth import authenticated_user_id
from detectiveboard.config import BASE_DIR
from detectiveboard.content import HOME_FAQ, ContentPage, indexable_pages
from detectiveboard.database import db_session
from detectiveboard.services import share as share_service
from detectiveboard.updates import UpdatePost

bp = Blueprint("pages", __name__)

STATIC_IMG_DIR = BASE_DIR / "static" / "img"


def _site_url() -> str:
    return cast("str", current_app.config["SITE_URL"])


def _site_same_as() -> list[str]:
    return cast("list[str]", current_app.config.get("SITE_SAME_AS", []))


@bp.before_app_request
def redirect_www_to_apex() -> WerkzeugResponse | None:
    """Permanently redirect ``www.`` requests to the bare domain.

    Serving the same content on two hosts splits search ranking signals, so
    every ``www.`` URL is collapsed onto the canonical apex host.
    """
    host = request.host
    if not host.startswith("www."):
        return None
    target = f"https://{host[4:]}{request.full_path.rstrip('?')}"
    # 308 preserves method and body for non-GET API calls.
    code = 301 if request.method in ("GET", "HEAD") else 308
    return redirect(target, code=code)


@bp.app_context_processor
def inject_site_url() -> dict[str, object]:
    return {
        "site_url": _site_url(),
        "site_same_as": _site_same_as(),
    }


@bp.route("/health")
def health() -> Response:
    return jsonify({"message": "OK"})


@bp.route("/assets/<path:filename>")
def serve_assets(filename: str) -> Response:
    return send_from_directory(str(BASE_DIR / "assets"), filename)


@bp.route("/static/uploads/<path:filename>")
def serve_uploaded_image(filename: str) -> Response:
    if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
        abort(404)
    upload_folder = cast("str", current_app.config["UPLOAD_FOLDER"])
    return send_from_directory(upload_folder, filename)


@bp.route("/favicon.ico")
def favicon() -> Response:
    return send_from_directory(
        str(STATIC_IMG_DIR), "favicon.ico", mimetype="image/x-icon", max_age=86400
    )


@bp.route("/apple-touch-icon.png")
def apple_touch_icon() -> Response:
    return send_from_directory(str(STATIC_IMG_DIR), "apple-touch-icon.png", max_age=86400)


@bp.route("/robots.txt")
def robots_txt() -> Response:
    body = render_template("seo/robots.txt")
    return Response(body, mimetype="text/plain")


@bp.route("/llms.txt")
def llms_txt() -> Response:
    updates_dir = current_app.config.get("UPDATES_DIR")
    all_pages = indexable_pages(updates_dir)
    static_pages = [page for page in all_pages if isinstance(page, ContentPage)]
    update_posts = [page for page in all_pages if isinstance(page, UpdatePost)]
    body = render_template(
        "seo/llms.txt",
        pages=static_pages,
        updates=update_posts,
    )
    return Response(body, mimetype="text/plain")


@bp.route("/<key>.txt")
def indexnow_key_file(key: str) -> Response | tuple[str, int]:
    configured_key = cast("str", current_app.config.get("INDEXNOW_KEY", ""))
    if configured_key and hmac.compare_digest(key, configured_key):
        return Response(configured_key, mimetype="text/plain")
    return render_template("404.html"), 404


@bp.route("/sitemap.xml")
def sitemap_xml() -> Response:
    updates_dir = current_app.config.get("UPDATES_DIR")
    body = render_template("seo/sitemap.xml", pages=indexable_pages(updates_dir))
    return Response(body, mimetype="application/xml")


@bp.route("/site.webmanifest")
def web_manifest() -> Response:
    body = render_template("seo/site.webmanifest")
    return Response(body, mimetype="application/manifest+json")


@bp.route("/")
def home() -> WerkzeugResponse:
    if authenticated_user_id() is not None:
        resp = redirect(url_for("pages.board"), code=302)
        resp.headers["Cache-Control"] = "no-store"
        resp.vary.add("Cookie")
        return resp
    resp = make_response(render_template("home.html", faq=HOME_FAQ))
    resp.vary.add("Cookie")
    return resp


@bp.route("/board")
def board() -> str:
    return render_template("index.html")


@bp.route("/share/<token>")
def share_board(token: str) -> str | tuple[str, int]:
    with db_session() as session:
        board_id = share_service.get_board_id_by_share_token(session, token)
    if board_id is None:
        return (
            render_template(
                "404.html",
                page_title="Board not found",
                page_message="This board is no longer shared or the link is invalid.",
            ),
            404,
        )
    return render_template("shared.html", token=token)
