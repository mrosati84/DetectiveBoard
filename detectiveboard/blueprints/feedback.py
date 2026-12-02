"""Feedback API endpoint (bug reports and feature requests via GitHub Issues)."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify, request

from detectiveboard.auth import current_user_id, require_auth
from detectiveboard.config import (
    FEEDBACK_DESCRIPTION_MAX_LEN,
    FEEDBACK_TITLE_MAX_LEN,
)
from detectiveboard.extensions import limiter
from detectiveboard.services import feedback as feedback_service
from detectiveboard.services.feedback import FEEDBACK_TYPE_META, FeedbackError

bp = Blueprint("feedback", __name__)


@bp.route("/api/feedback", methods=["POST"])
@require_auth
@limiter.limit(lambda: cast("str", current_app.config["RATE_LIMIT_FEEDBACK"]))
def submit_feedback() -> tuple[Response, int]:
    raw = request.get_json(silent=True)
    if not isinstance(raw, dict):
        return jsonify({"error": "Invalid JSON body"}), 400
    data = cast("dict[str, object]", raw)

    raw_type = data.get("type")
    raw_title = data.get("title")
    raw_description = data.get("description")

    feedback_type = raw_type.strip().lower() if isinstance(raw_type, str) else ""
    title = raw_title.strip() if isinstance(raw_title, str) else ""
    description = raw_description.strip() if isinstance(raw_description, str) else ""

    if feedback_type not in FEEDBACK_TYPE_META:
        return jsonify({"error": "Type must be 'bug' or 'feature'"}), 400
    if not title:
        return jsonify({"error": "Title is required"}), 400
    if len(title) > FEEDBACK_TITLE_MAX_LEN:
        return (
            jsonify(
                {
                    "error": f"Title must be at most {FEEDBACK_TITLE_MAX_LEN} characters"
                }
            ),
            400,
        )
    if not description:
        return jsonify({"error": "Description is required"}), 400
    if len(description) > FEEDBACK_DESCRIPTION_MAX_LEN:
        return (
            jsonify(
                {
                    "error": (
                        f"Description must be at most "
                        f"{FEEDBACK_DESCRIPTION_MAX_LEN} characters"
                    )
                }
            ),
            400,
        )

    token = cast("str", current_app.config.get("GITHUB_TOKEN", ""))
    repo = cast("str", current_app.config.get("GITHUB_REPO", ""))

    try:
        result = feedback_service.create_github_issue(
            repo,
            token,
            feedback_type=feedback_type,
            title=title,
            description=description,
            user_id=current_user_id(),
        )
    except FeedbackError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify(result), 201
