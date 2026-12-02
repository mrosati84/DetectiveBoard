"""Feedback service: creates GitHub issues for bug reports and feature requests."""

import json
import logging
import re
import urllib.error
import urllib.request
from typing import cast

logger = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

FEEDBACK_TYPE_META: dict[str, dict[str, str]] = {
    "bug": {
        "label": "bug",
        "prefix": "[Bug]",
        "display": "Bug Report",
    },
    "feature": {
        "label": "enhancement",
        "prefix": "[Feature]",
        "display": "Feature Request",
    },
}


class FeedbackError(Exception):
    """Raised when creating a GitHub issue fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def build_issue_title(feedback_type: str, title: str) -> str:
    prefix = FEEDBACK_TYPE_META[feedback_type]["prefix"]
    return f"{prefix} {title}"


def build_issue_body(feedback_type: str, description: str, user_id: int) -> str:
    display = FEEDBACK_TYPE_META[feedback_type]["display"]
    return (
        f"**Type:** {display}\n"
        f"**Submitted by:** User #{user_id}\n\n"
        "---\n\n"
        f"{description}"
    )


def create_github_issue(
    repo: str,
    token: str,
    *,
    feedback_type: str,
    title: str,
    description: str,
    user_id: int,
    timeout: float = 10.0,
) -> dict[str, object]:
    """Create an issue on GitHub and return its number and HTML URL."""
    if not token:
        raise FeedbackError("Feedback submission is not configured", status_code=503)
    if not _REPO_RE.match(repo):
        raise FeedbackError("Invalid GitHub repository configuration", status_code=503)

    meta = FEEDBACK_TYPE_META[feedback_type]
    payload = {
        "title": build_issue_title(feedback_type, title),
        "body": build_issue_body(feedback_type, description, user_id),
        "labels": [meta["label"]],
    }
    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        url=f"{GITHUB_API_BASE}/repos/{repo}/issues",
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "DetectiveBoard-Feedback",
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        logger.warning(
            "GitHub API rejected issue creation (status=%s)", exc.code
        )
        raise FeedbackError(
            "Unable to submit feedback right now. Please try again later.",
            status_code=502,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("GitHub API network error during issue creation: %s", exc)
        raise FeedbackError(
            "Unable to reach GitHub right now. Please try again later.",
            status_code=502,
        ) from exc

    try:
        parsed = cast("dict[str, object]", json.loads(raw))
        issue_number = cast("int", parsed["number"])
        issue_url = cast("str", parsed["html_url"])
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("Unexpected GitHub API response payload")
        raise FeedbackError(
            "Unexpected response from GitHub.",
            status_code=502,
        ) from exc

    return {"issue_number": issue_number, "issue_url": issue_url}
