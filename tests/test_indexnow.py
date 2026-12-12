"""Tests for IndexNow key verification route, payload builder, and CLI."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import cast

import pytest
from flask.testing import FlaskClient

from app import app
from detectiveboard.config import DEFAULT_INDEXNOW_ENDPOINT, parse_indexnow_key
from detectiveboard.content import indexable_pages
from detectiveboard.indexnow import (
    build_payload,
    collect_indexable_urls,
    main,
    run_notify,
    submit_urls,
)

SAMPLE_KEY = "a1b2c3d4e5f6g7h8"
SITE_URL: str = cast("str", app.config["SITE_URL"])


class _FakeResponse:
    def __init__(self, status: int) -> None:
        self.status: int = status

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_parse_indexnow_key_validation() -> None:
    assert parse_indexnow_key(None) == ""
    assert parse_indexnow_key("") == ""
    assert parse_indexnow_key("   ") == ""
    assert parse_indexnow_key(f"  {SAMPLE_KEY}  ") == SAMPLE_KEY
    assert parse_indexnow_key("abcd-1234-EFGH") == "abcd-1234-EFGH"

    for bad in ("short", "bad/key-1234", "bad..key1234", "bad key 1234", "x" * 129):
        with pytest.raises(ValueError, match="INDEXNOW_KEY"):
            _ = parse_indexnow_key(bad)


def test_indexnow_key_route_when_configured(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "INDEXNOW_KEY", SAMPLE_KEY)

    resp = client.get(f"/{SAMPLE_KEY}.txt")
    assert resp.status_code == 200
    assert resp.mimetype == "text/plain"
    assert resp.get_data(as_text=True) == SAMPLE_KEY


def test_indexnow_key_route_returns_404_when_unset_or_wrong_key(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "INDEXNOW_KEY", "")
    resp_unset = client.get(f"/{SAMPLE_KEY}.txt")
    assert resp_unset.status_code == 404
    assert '<meta name="robots" content="noindex, follow">' in resp_unset.get_data(
        as_text=True
    )

    monkeypatch.setitem(app.config, "INDEXNOW_KEY", SAMPLE_KEY)
    resp_wrong = client.get("/wrong-key-12345678.txt")
    assert resp_wrong.status_code == 404
    assert '<meta name="robots" content="noindex, follow">' in resp_wrong.get_data(
        as_text=True
    )


def test_robots_and_llms_txt_unaffected_when_indexnow_configured(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(app.config, "INDEXNOW_KEY", SAMPLE_KEY)

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert robots.mimetype == "text/plain"
    assert "User-agent: *" in robots.get_data(as_text=True)

    llms = client.get("/llms.txt")
    assert llms.status_code == 200
    assert llms.mimetype == "text/plain"
    assert llms.get_data(as_text=True).startswith("# DetectiveBoard\n")


def test_collect_indexable_urls_matches_indexable_pages(tmp_path: Path) -> None:
    urls = collect_indexable_urls("https://example.com/")
    expected = [f"https://example.com{page.path}" for page in indexable_pages()]
    assert urls == expected

    urls_no_updates = collect_indexable_urls("https://example.com", updates_dir=tmp_path)
    expected_no_updates = [
        f"https://example.com{page.path}" for page in indexable_pages(tmp_path)
    ]
    assert urls_no_updates == expected_no_updates


def test_build_payload() -> None:
    urls = ["https://example.com/", "https://example.com/guides/"]
    payload = build_payload(urls, site_url="https://example.com/", key=SAMPLE_KEY)
    assert payload == {
        "host": "example.com",
        "key": SAMPLE_KEY,
        "keyLocation": f"https://example.com/{SAMPLE_KEY}.txt",
        "urlList": urls,
    }

    with pytest.raises(ValueError, match="missing hostname"):
        _ = build_payload(urls, site_url="not-a-url", key=SAMPLE_KEY)

    with pytest.raises(ValueError, match="INDEXNOW_KEY"):
        _ = build_payload(urls, site_url="https://example.com", key="")


@pytest.mark.parametrize("status_code", [200, 202])
def test_submit_urls_success(
    monkeypatch: pytest.MonkeyPatch, status_code: int
) -> None:
    captured: dict[str, object] = {}

    def fake_urlopen(req: urllib.request.Request, timeout: float = 10.0) -> _FakeResponse:
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["content_type"] = req.get_header("Content-type")
        assert isinstance(req.data, bytes)
        captured["body"] = json.loads(req.data.decode("utf-8"))
        captured["timeout"] = timeout
        return _FakeResponse(status_code)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    urls = ["https://example.com/", "https://example.com/updates/"]
    result = submit_urls(
        urls,
        site_url="https://example.com",
        key=SAMPLE_KEY,
        endpoint="https://api.indexnow.org/indexnow",
        timeout=5.0,
    )

    assert result.status == "submitted"
    assert result.http_status == status_code
    assert result.urls == tuple(urls)
    assert captured["url"] == "https://api.indexnow.org/indexnow"
    assert captured["method"] == "POST"
    assert captured["content_type"] == "application/json; charset=utf-8"
    assert captured["timeout"] == 5.0
    assert captured["body"] == {
        "host": "example.com",
        "key": SAMPLE_KEY,
        "keyLocation": f"https://example.com/{SAMPLE_KEY}.txt",
        "urlList": urls,
    }


def test_submit_urls_handles_http_and_url_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_http_error(
        req: urllib.request.Request, timeout: float = 10.0
    ) -> _FakeResponse:
        raise urllib.error.HTTPError(
            req.full_url, 422, "Unprocessable Entity", Message(), None
        )

    monkeypatch.setattr(urllib.request, "urlopen", raise_http_error)
    res_http = submit_urls(
        ["https://example.com/"], site_url="https://example.com", key=SAMPLE_KEY
    )
    assert res_http.status == "error"
    assert res_http.http_status == 422

    def raise_url_error(
        _req: urllib.request.Request, timeout: float = 10.0
    ) -> _FakeResponse:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", raise_url_error)
    res_url = submit_urls(
        ["https://example.com/"], site_url="https://example.com", key=SAMPLE_KEY
    )
    assert res_url.status == "error"
    assert res_url.http_status is None
    assert "connection refused" in res_url.message


def test_run_notify_skips_when_key_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    monkeypatch.setenv("SITE_URL", "https://example.com")

    called = False

    def fail_urlopen(*_args: object, **_kwargs: object) -> _FakeResponse:
        nonlocal called
        called = True
        return _FakeResponse(200)

    monkeypatch.setattr(urllib.request, "urlopen", fail_urlopen)

    result = run_notify()
    assert result.status == "skipped"
    assert not called
    assert result.endpoint == DEFAULT_INDEXNOW_ENDPOINT


def test_run_notify_dry_run_and_live(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INDEXNOW_KEY", SAMPLE_KEY)
    monkeypatch.setenv("SITE_URL", "https://example.com")
    monkeypatch.delenv("INDEXNOW_ENDPOINT", raising=False)

    called = False

    def fake_urlopen(_req: urllib.request.Request, timeout: float = 10.0) -> _FakeResponse:
        nonlocal called
        called = True
        return _FakeResponse(202)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    dry = run_notify(["/guides/", "https://example.com/updates/"], dry_run=True)
    assert dry.status == "dry_run"
    assert dry.urls == (
        "https://example.com/guides/",
        "https://example.com/updates/",
    )
    assert not called

    live = run_notify(["/guides/"])
    assert live.status == "submitted"
    assert live.http_status == 202
    assert live.urls == ("https://example.com/guides/",)
    assert called


def test_main_exit_codes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("detectiveboard.indexnow.load_dotenv", lambda: False)
    monkeypatch.setenv("SITE_URL", "https://example.com")

    # Skipped when unset -> exit 0
    monkeypatch.delenv("INDEXNOW_KEY", raising=False)
    assert main([]) == 0
    assert "skipping" in capsys.readouterr().out.lower()

    # Dry run -> exit 0
    monkeypatch.setenv("INDEXNOW_KEY", SAMPLE_KEY)
    assert main(["--dry-run", "/"]) == 0
    out = capsys.readouterr().out
    assert "dry run" in out.lower()
    assert "https://example.com/" in out

    # Live error -> exit 1
    def raise_url_error(
        _req: urllib.request.Request, timeout: float = 10.0
    ) -> _FakeResponse:
        raise urllib.error.URLError("timeout")

    monkeypatch.setattr(urllib.request, "urlopen", raise_url_error)
    assert main(["--endpoint", "https://custom.example/indexnow", "/"]) == 1
    assert "timeout" in capsys.readouterr().err.lower()

    # Invalid key -> exit 1
    monkeypatch.setenv("INDEXNOW_KEY", "bad")
    assert main(["--dry-run"]) == 1
    assert "INDEXNOW_KEY" in capsys.readouterr().err
