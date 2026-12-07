"""In-app feedback (bug reports & feature requests via GitHub Issues)."""

import io
import json
import urllib.error
import urllib.request
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from flask.testing import FlaskClient
from sqlalchemy import insert

from app import app
from detectiveboard.auth import create_token
from detectiveboard.config import (
    FEEDBACK_DESCRIPTION_MAX_LEN,
    FEEDBACK_TITLE_MAX_LEN,
)
from detectiveboard.database import db_session
from detectiveboard.models import User
from detectiveboard.services import accounts
from tests.auth_helpers import auth_cookie_header


def _auth_headers(user_id: int = 42) -> dict[str, str]:
    username = f"feedback_user_{user_id}"
    with db_session() as session:
        if accounts.get_user_by_id(session, user_id) is None:
            session.execute(
                insert(User).values(
                    id=user_id, username=username, password_hash="not-a-real-hash"
                )
            )
            session.commit()
    with app.app_context():
        token = create_token(user_id)
    return auth_cookie_header(token)


def _fake_github_response(
    number: int = 42,
    url: str = "https://github.com/mrosati84/DetectiveBoard/issues/42",
) -> MagicMock:
    body = json.dumps({"number": number, "html_url": url}).encode("utf-8")
    cm = MagicMock()
    cm.__enter__.return_value = io.BytesIO(body)
    cm.__exit__.return_value = False
    return cm


def test_board_page_has_feedback_button_and_modal(client: FlaskClient) -> None:
    html = client.get("/board").get_data(as_text=True)
    assert 'id="feedback-btn"' in html
    assert 'id="feedback-modal-overlay"' in html
    assert 'name="feedback_type" value="bug"' in html
    assert 'name="feedback_type" value="feature"' in html
    assert 'id="feedback-title"' in html
    assert 'id="feedback-description"' in html
    assert 'id="feedback-submit-btn"' in html


def test_feedback_requires_authentication(client: FlaskClient) -> None:
    res = client.post(
        "/api/feedback",
        json={"type": "bug", "title": "Broken", "description": "Details"},
    )
    assert res.status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "invalid", "title": "T", "description": "D"},
        {"type": "bug", "title": "   ", "description": "D"},
        {"type": "bug", "title": "T", "description": "   "},
        {"type": "bug", "title": "x" * (FEEDBACK_TITLE_MAX_LEN + 1), "description": "D"},
        {
            "type": "feature",
            "title": "T",
            "description": "x" * (FEEDBACK_DESCRIPTION_MAX_LEN + 1),
        },
    ],
)
def test_feedback_validation_errors(
    client: FlaskClient, payload: dict[str, object]
) -> None:
    headers = _auth_headers()
    res = client.post("/api/feedback", json=payload, headers=headers)
    assert res.status_code == 400
    assert "error" in res.get_json()


def test_feedback_returns_503_when_token_not_configured(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "GITHUB_TOKEN", "")
    headers = _auth_headers()
    res = client.post(
        "/api/feedback",
        json={"type": "bug", "title": "Crash", "description": "Steps"},
        headers=headers,
    )
    assert res.status_code == 503
    assert "not configured" in res.get_json()["error"].lower()


def test_submit_bug_creates_github_issue_with_user_id_only(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "GITHUB_TOKEN", "github_pat_test_secret")
    monkeypatch.setitem(app.config, "GITHUB_REPO", "mrosati84/DetectiveBoard")
    user_id = 42
    headers = _auth_headers(user_id=user_id)

    captured: list[urllib.request.Request] = []

    def fake_urlopen(req: urllib.request.Request, timeout: float = 10.0) -> MagicMock:
        captured.append(req)
        return _fake_github_response(
            number=7,
            url="https://github.com/mrosati84/DetectiveBoard/issues/7",
        )

    with patch("detectiveboard.services.feedback.urllib.request.urlopen", side_effect=fake_urlopen):
        res = client.post(
            "/api/feedback",
            json={
                "type": "bug",
                "title": "Yarn misaligned",
                "description": "Dragging card offsets yarn.",
            },
            headers=headers,
        )

    assert res.status_code == 201
    assert res.get_json() == {
        "issue_number": 7,
        "issue_url": "https://github.com/mrosati84/DetectiveBoard/issues/7",
    }

    assert len(captured) == 1
    req = captured[0]
    assert req.full_url == "https://api.github.com/repos/mrosati84/DetectiveBoard/issues"
    assert req.get_method() == "POST"
    assert req.get_header("Authorization") == "Bearer github_pat_test_secret"

    sent = json.loads(cast("bytes", req.data).decode("utf-8"))
    assert sent["title"] == "[Bug] Yarn misaligned"
    assert sent["labels"] == ["bug"]
    assert f"User #{user_id}" in sent["body"]
    assert "Dragging card offsets yarn." in sent["body"]


def test_submit_feature_uses_enhancement_label(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "GITHUB_TOKEN", "github_pat_test_secret")
    monkeypatch.setitem(app.config, "GITHUB_REPO", "mrosati84/DetectiveBoard")
    user_id = 99
    headers = _auth_headers(user_id=user_id)

    captured: list[urllib.request.Request] = []

    def fake_urlopen(req: urllib.request.Request, timeout: float = 10.0) -> MagicMock:
        captured.append(req)
        return _fake_github_response(
            number=8,
            url="https://github.com/mrosati84/DetectiveBoard/issues/8",
        )

    with patch("detectiveboard.services.feedback.urllib.request.urlopen", side_effect=fake_urlopen):
        res = client.post(
            "/api/feedback",
            json={
                "type": "feature",
                "title": "Dark mode",
                "description": "Please add dark cork theme.",
            },
            headers=headers,
        )

    assert res.status_code == 201
    sent = json.loads(cast("bytes", captured[0].data).decode("utf-8"))
    assert sent["title"] == "[Feature] Dark mode"
    assert sent["labels"] == ["enhancement"]
    assert "Feature Request" in sent["body"]
    assert f"User #{user_id}" in sent["body"]


def test_feedback_handles_github_http_error(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "GITHUB_TOKEN", "github_pat_secret_123")
    monkeypatch.setitem(app.config, "GITHUB_REPO", "mrosati84/DetectiveBoard")
    headers = _auth_headers()

    http_err = urllib.error.HTTPError(
        url="https://api.github.com/repos/mrosati84/DetectiveBoard/issues",
        code=403,
        msg="Forbidden",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(b'{"message": "Resource not accessible"}'),
    )
    with patch(
        "detectiveboard.services.feedback.urllib.request.urlopen",
        side_effect=http_err,
    ):
        res = client.post(
            "/api/feedback",
            json={"type": "bug", "title": "Oops", "description": "Details"},
            headers=headers,
        )

    assert res.status_code == 502
    err_text = res.get_json()["error"]
    assert "github_pat_secret_123" not in err_text


def test_feedback_handles_network_error(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "GITHUB_TOKEN", "github_pat_secret_123")
    monkeypatch.setitem(app.config, "GITHUB_REPO", "mrosati84/DetectiveBoard")
    headers = _auth_headers()

    with patch(
        "detectiveboard.services.feedback.urllib.request.urlopen",
        side_effect=urllib.error.URLError("DNS failure"),
    ):
        res = client.post(
            "/api/feedback",
            json={"type": "bug", "title": "Oops", "description": "Details"},
            headers=headers,
        )

    assert res.status_code == 502
    assert "error" in res.get_json()


def test_feedback_rate_limit(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "GITHUB_TOKEN", "github_pat_test_secret")
    monkeypatch.setitem(app.config, "GITHUB_REPO", "mrosati84/DetectiveBoard")
    monkeypatch.setitem(app.config, "RATE_LIMIT_FEEDBACK", "2 per hour")
    headers = _auth_headers()

    with patch(
        "detectiveboard.services.feedback.urllib.request.urlopen",
        side_effect=lambda req, timeout=10.0: _fake_github_response(),
    ):
        for _ in range(2):
            res = client.post(
                "/api/feedback",
                json={"type": "bug", "title": "T", "description": "D"},
                headers=headers,
            )
            assert res.status_code == 201
        res = client.post(
            "/api/feedback",
            json={"type": "bug", "title": "T", "description": "D"},
            headers=headers,
        )
        assert res.status_code == 429
