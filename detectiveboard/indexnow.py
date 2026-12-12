"""Deploy-time CLI and helpers for submitting indexable URLs to IndexNow.

Run after deploy (e.g. ``python -m detectiveboard.indexnow``) to notify
IndexNow-compatible search engines (Bing, ChatGPT Search, etc.) about new or
updated pages. When ``INDEXNOW_KEY`` is unset, the command exits cleanly
without making any network requests.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from dotenv import load_dotenv

from detectiveboard.config import (
    DEFAULT_INDEXNOW_ENDPOINT,
    DEFAULT_SITE_URL,
    parse_indexnow_key,
)
from detectiveboard.content import indexable_pages

IndexNowStatus = Literal["submitted", "skipped", "dry_run", "error"]


@dataclass(frozen=True)
class IndexNowResult:
    """Outcome of an IndexNow notification run."""

    status: IndexNowStatus
    urls: tuple[str, ...]
    endpoint: str
    http_status: int | None = None
    message: str = ""


def collect_indexable_urls(
    site_url: str,
    updates_dir: Path | str | None = None,
) -> list[str]:
    """Return canonical URLs for every page returned by ``indexable_pages``."""
    base = site_url.rstrip("/")
    return [f"{base}{page.path}" for page in indexable_pages(updates_dir)]


def _normalize_urls(urls: Sequence[str], *, site_url: str) -> list[str]:
    base = site_url.rstrip("/")
    normalized: list[str] = []
    for raw in urls:
        item = raw.strip()
        if not item:
            continue
        if item.startswith(("http://", "https://")):
            normalized.append(item)
        elif item.startswith("/"):
            normalized.append(f"{base}{item}")
        else:
            normalized.append(f"{base}/{item}")
    return normalized


def build_payload(
    urls: Sequence[str],
    *,
    site_url: str,
    key: str,
) -> dict[str, object]:
    """Build the JSON request body required by the IndexNow protocol."""
    base = site_url.rstrip("/")
    parsed = urllib.parse.urlparse(base)
    host = parsed.hostname
    if not host:
        raise ValueError(f"Invalid SITE_URL {site_url!r}: missing hostname")
    if not key:
        raise ValueError("INDEXNOW_KEY must be non-empty")
    return {
        "host": host,
        "key": key,
        "keyLocation": f"{base}/{key}.txt",
        "urlList": list(urls),
    }


def submit_urls(
    urls: Sequence[str],
    *,
    site_url: str,
    key: str,
    endpoint: str = DEFAULT_INDEXNOW_ENDPOINT,
    timeout: float = 10.0,
) -> IndexNowResult:
    """POST ``urls`` to the IndexNow ``endpoint`` as JSON."""
    url_list = tuple(urls)
    if not url_list:
        return IndexNowResult(
            status="skipped",
            urls=(),
            endpoint=endpoint,
            message="No URLs to submit.",
        )

    payload = build_payload(url_list, site_url=site_url, key=key)
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status_code = cast("int", getattr(response, "status", response.getcode()))
    except urllib.error.HTTPError as exc:
        return IndexNowResult(
            status="error",
            urls=url_list,
            endpoint=endpoint,
            http_status=exc.code,
            message=f"IndexNow request failed with HTTP {exc.code}: {exc.reason}",
        )
    except urllib.error.URLError as exc:
        return IndexNowResult(
            status="error",
            urls=url_list,
            endpoint=endpoint,
            message=f"IndexNow request failed: {exc.reason}",
        )

    if status_code in (200, 202):
        return IndexNowResult(
            status="submitted",
            urls=url_list,
            endpoint=endpoint,
            http_status=status_code,
            message=(
                f"Submitted {len(url_list)} URL(s) to IndexNow "
                f"(HTTP {status_code})."
            ),
        )

    return IndexNowResult(
        status="error",
        urls=url_list,
        endpoint=endpoint,
        http_status=status_code,
        message=f"Unexpected HTTP {status_code} response from IndexNow.",
    )


def run_notify(
    urls: Sequence[str] | None = None,
    *,
    dry_run: bool = False,
    updates_dir: Path | str | None = None,
    endpoint: str | None = None,
    timeout: float = 10.0,
) -> IndexNowResult:
    """Read config from environment and submit (or dry-run) URLs to IndexNow."""
    site_url = (os.getenv("SITE_URL") or DEFAULT_SITE_URL).rstrip("/")
    resolved_endpoint = (
        endpoint or os.getenv("INDEXNOW_ENDPOINT") or DEFAULT_INDEXNOW_ENDPOINT
    ).strip()
    key = parse_indexnow_key(os.getenv("INDEXNOW_KEY"))

    target_urls = (
        collect_indexable_urls(site_url, updates_dir=updates_dir)
        if urls is None
        else _normalize_urls(urls, site_url=site_url)
    )

    if not key:
        return IndexNowResult(
            status="skipped",
            urls=tuple(target_urls),
            endpoint=resolved_endpoint,
            message="INDEXNOW_KEY is not configured; skipping IndexNow notification.",
        )

    if not target_urls:
        return IndexNowResult(
            status="skipped",
            urls=(),
            endpoint=resolved_endpoint,
            message="No URLs to submit.",
        )

    if dry_run:
        # Validate payload construction even in dry-run mode.
        _ = build_payload(target_urls, site_url=site_url, key=key)
        return IndexNowResult(
            status="dry_run",
            urls=tuple(target_urls),
            endpoint=resolved_endpoint,
            message=(
                f"Dry run: would submit {len(target_urls)} URL(s) to "
                f"{resolved_endpoint}."
            ),
        )

    return submit_urls(
        target_urls,
        site_url=site_url,
        key=key,
        endpoint=resolved_endpoint,
        timeout=timeout,
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m detectiveboard.indexnow",
        description="Submit DetectiveBoard URLs to IndexNow.",
    )
    _ = parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configuration and print URLs without sending a request.",
    )
    _ = parser.add_argument(
        "--endpoint",
        default=None,
        help=(
            "Override the IndexNow endpoint URL "
            f"(default: {DEFAULT_INDEXNOW_ENDPOINT})."
        ),
    )
    _ = parser.add_argument(
        "urls",
        nargs="*",
        help="Optional paths or full URLs to submit instead of all indexable pages.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _ = load_dotenv()
    args = _build_arg_parser().parse_args(argv)
    urls_arg = cast("list[str]", args.urls)
    dry_run = cast("bool", args.dry_run)
    endpoint = cast("str | None", args.endpoint)

    try:
        result = run_notify(
            urls_arg if urls_arg else None,
            dry_run=dry_run,
            endpoint=endpoint,
        )
    except ValueError as exc:
        print(f"IndexNow configuration error: {exc}", file=sys.stderr)
        return 1

    stream = sys.stderr if result.status == "error" else sys.stdout
    print(result.message, file=stream)
    if result.status == "dry_run":
        for url in result.urls:
            print(f"  - {url}")
    return 1 if result.status == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
