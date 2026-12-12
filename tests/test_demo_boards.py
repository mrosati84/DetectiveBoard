"""Tests for interactive read-only demo boards and template links."""

from typing import cast

import pytest
from flask.testing import FlaskClient

from detectiveboard.config import (
    ALLOWED_CARD_COLORS,
    ALLOWED_SYMBOL_COLORS,
    ALLOWED_SYMBOL_TYPES,
)
from detectiveboard.demo_boards import DEMO_BOARDS, get_demo_board_payload

EXPECTED_SLUGS = (
    "murder-mystery",
    "true-crime",
    "novel-plot",
    "rpg-campaign",
)


def test_demo_board_registry_contains_expected_slugs() -> None:
    assert tuple(DEMO_BOARDS.keys()) == EXPECTED_SLUGS


def test_get_demo_board_payload_returns_deep_copy() -> None:
    payload = get_demo_board_payload("murder-mystery")
    assert payload is not None
    board_meta = cast("dict[str, object]", payload["board"])
    board_meta["name"] = "Mutated"
    fresh = get_demo_board_payload("murder-mystery")
    assert fresh is not None
    assert cast("dict[str, object]", fresh["board"])["name"] != "Mutated"


@pytest.mark.parametrize("slug", EXPECTED_SLUGS)
def test_demo_board_page_renders_readonly_viewer(
    client: FlaskClient, slug: str
) -> None:
    resp = client.get(f"/demo/{slug}")
    assert resp.status_code == 200
    assert resp.mimetype == "text/html"
    html = resp.get_data(as_text=True)
    assert '<meta name="robots" content="noindex, follow">' in html
    assert 'rel="canonical"' not in html
    assert f'data-board-url="/api/demo/{slug}"' in html
    assert "Interactive demo" in html
    assert 'href="/detective-board-template"' in html
    board_meta = cast("dict[str, object]", DEMO_BOARDS[slug]["board"])
    assert f"{board_meta['name']} — Interactive Demo | DetectiveBoard" in html


def test_unknown_demo_board_page_returns_404(client: FlaskClient) -> None:
    resp = client.get("/demo/nonexistent")
    assert resp.status_code == 404
    html = resp.get_data(as_text=True)
    assert '<meta name="robots" content="noindex, follow">' in html
    assert 'rel="canonical"' not in html


@pytest.mark.parametrize("slug", EXPECTED_SLUGS)
def test_demo_board_api_returns_valid_payload(client: FlaskClient, slug: str) -> None:
    resp = client.get(f"/api/demo/{slug}")
    assert resp.status_code == 200
    data = cast("dict[str, object]", resp.get_json())

    board = cast("dict[str, object]", data["board"])
    assert isinstance(board["id"], int)
    assert isinstance(board["name"], str) and board["name"]

    cards = cast("list[dict[str, object]]", data["cards"])
    notes = cast("list[dict[str, object]]", data["notes"])
    symbols = cast("list[dict[str, object]]", data["symbols"])
    connections = cast("list[dict[str, object]]", data["connections"])

    assert 5 <= len(cards) <= 7
    assert 2 <= len(notes) <= 3
    assert 2 <= len(symbols) <= 3
    assert 5 <= len(connections) <= 8

    card_ids: set[int] = set()
    for card in cards:
        cid = cast("int", card["id"])
        assert cid not in card_ids
        card_ids.add(cid)
        assert isinstance(card["title"], str) and card["title"]
        assert isinstance(card["description"], str) and card["description"]
        assert card["image_path"] is None
        assert card["color"] in ALLOWED_CARD_COLORS
        assert card["pin_position"] in {"center", "left", "right"}
        assert isinstance(card["inactive"], bool)
        assert isinstance(card["pos_x"], (int, float))
        assert isinstance(card["pos_y"], (int, float))
        assert isinstance(card["z_index"], int)

    for note in notes:
        assert isinstance(note["id"], int)
        assert isinstance(note["content"], str) and note["content"]
        assert isinstance(note["pos_x"], (int, float))
        assert isinstance(note["pos_y"], (int, float))
        assert isinstance(note["z_index"], int)

    for symbol in symbols:
        assert isinstance(symbol["id"], int)
        assert symbol["symbol_type"] in ALLOWED_SYMBOL_TYPES
        assert symbol["color"] in ALLOWED_SYMBOL_COLORS
        assert isinstance(symbol["pos_x"], (int, float))
        assert isinstance(symbol["pos_y"], (int, float))
        assert isinstance(symbol["width"], (int, float))
        assert isinstance(symbol["height"], (int, float))
        assert isinstance(symbol["rotation"], (int, float))
        assert isinstance(symbol["z_index"], int)

    for conn in connections:
        assert isinstance(conn["id"], int)
        c1 = cast("int", conn["card_id_1"])
        c2 = cast("int", conn["card_id_2"])
        assert c1 in card_ids
        assert c2 in card_ids
        assert c1 != c2


def test_unknown_demo_board_api_returns_404_json(client: FlaskClient) -> None:
    resp = client.get("/api/demo/nonexistent")
    assert resp.status_code == 404
    assert resp.get_json() == {"error": "Demo board not found"}


def test_template_page_links_to_all_demo_boards(client: FlaskClient) -> None:
    resp = client.get("/detective-board-template")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    for slug in EXPECTED_SLUGS:
        assert f'href="/demo/{slug}"' in html
    assert html.count("Explore live demo") == len(EXPECTED_SLUGS)
