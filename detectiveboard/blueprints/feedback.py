"""Feedback API endpoint (bug reports and feature requests via GitHub Issues)."""

from typing import cast

from flask import Blueprint, Response, current_app, jsonify

from detectiveboard.auth import current_user_id, json_body, require_auth
from detectiveboard.config import (
    FEEDBACK_DESCRIPTION_MAX_LEN,
    FEEDBACK_TITLE_MAX_LEN,
)
from detectiveboard.extensions import limiter
from detectiveboard.services import feedback as feedback_service
from detectiveboard.services.feedback import FEEDBACK_TYPE_META, FeedbackError
from detectiveboard.validation import require_str

bp = Blueprint("feedback", __name__)


@bp.route("/api/feedback", methods=["POST"])
@require_auth
@limiter.limit(lambda: cast("str", current_app.config["RATE_LIMIT_FEEDBACK"]))
def submit_feedback() -> tuple[Response, int]:
    data = json_body()

    feedback_type = require_str(
        data,
        "type",
        strip=True,
        lower=True,
        missing_message="Type must be 'bug' or 'feature'",
    )
    if feedback_type not in FEEDBACK_TYPE_META:
        return jsonify({"error": "Type must be 'bug' or 'feature'"}), 400
    title = require_str(data, "title", strip=True, missing_message="Title is required")
    if len(title) > FEEDBACK_TITLE_MAX_LEN:
        return (
            jsonify(
                {
                    "error": f"Title must be at most {FEEDBACK_TITLE_MAX_LEN} characters"
                }
            ),
            400,
        )
    description = require_str(
        data,
        "description",
        strip=True,
        missing_message="Description is required",
    )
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
