"""Regression tests for centralized JSON request parsing and field validation."""

import uuid
from typing import cast

import pytest
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from detectiveboard.config import (
    BOARD_NAME_MAX_LEN,
    CARD_DESCRIPTION_MAX_LEN,
    CARD_TITLE_MAX_LEN,
    NOTE_CONTENT_MAX_LEN,
    PASSWORD_MAX_LEN,
    USERNAME_MAX_LEN,
)
from detectiveboard.validation import (
    InvalidRequestError,
    optional_str,
    parse_bool,
    require_str,
)
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _unique_username(prefix: str = "val") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _auth(token: str) -> dict[str, str]:
    return auth_cookie_header(token)


def _assert_400_json(resp: TestResponse) -> str:
    assert resp.status_code == 400, (
        f"expected 400, got {resp.status_code}: {resp.get_data(as_text=True)}"
    )
    body = resp.get_json()
    assert isinstance(body, dict), f"expected JSON dict, got {body!r}"
    assert isinstance(body.get("error"), str) and body["error"]
    return cast("str", body["error"])


def _register(client: FlaskClient) -> tuple[str, str]:
    username = _unique_username()
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = cast("dict[str, object]", resp.get_json())
    user = cast("dict[str, object]", body["user"])
    return extract_auth_cookie(resp), cast("str", user["username"])


def _create_board(client: FlaskClient, token: str, name: str = "Board") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_auth(token))
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return cast("int", resp.get_json()["id"])


def _create_card(
    client: FlaskClient, token: str, board_id: int, title: str = "Card"
) -> int:
    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": title},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return cast("int", resp.get_json()["id"])


def _create_note(
    client: FlaskClient, token: str, board_id: int, content: str = "Note"
) -> int:
    resp = client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": content},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return cast("int", resp.get_json()["id"])


# --------------------------------------------------------------------------- #
# Malformed JSON & non-object JSON payloads across endpoints
# --------------------------------------------------------------------------- #

_BAD_JSON_RAW_BODIES = [
    "[]",
    '"hello"',
    "42",
    "true",
    "null",
    "{not valid json",
    '{"unterminated": ',
]


@pytest.mark.parametrize("raw_body", _BAD_JSON_RAW_BODIES)
def test_auth_endpoints_reject_malformed_and_non_dict_json(
    error_client: FlaskClient, raw_body: str
) -> None:
    for path in ("/api/auth/register", "/api/auth/login"):
        resp = error_client.post(
            path, data=raw_body, content_type="application/json"
        )
        _assert_400_json(resp)


@pytest.mark.parametrize("raw_body", _BAD_JSON_RAW_BODIES)
def test_authenticated_json_endpoints_reject_malformed_and_non_dict_json(
    error_client: FlaskClient, raw_body: str
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    card_id = _create_card(error_client, token, board_id)
    note_id = _create_note(error_client, token, board_id)

    endpoints = [
        ("POST", "/api/boards"),
        ("PATCH", f"/api/boards/{board_id}"),
        ("PATCH", f"/api/boards/{board_id}/positions"),
        ("POST", f"/api/boards/{board_id}/cards"),
        ("PUT", f"/api/cards/{card_id}"),
        ("POST", f"/api/boards/{board_id}/notes"),
        ("PUT", f"/api/notes/{note_id}"),
        ("POST", "/api/connections"),
        ("DELETE", "/api/connections"),
        ("POST", f"/api/boards/{board_id}/collaborators"),
        ("DELETE", f"/api/boards/{board_id}/collaborators"),
        ("POST", "/api/feedback"),
    ]
    for method, path in endpoints:
        resp = error_client.open(
            path,
            method=method,
            data=raw_body,
            content_type="application/json",
            headers=_auth(token),
        )
        _assert_400_json(resp)


# --------------------------------------------------------------------------- #
# Auth field types
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad_value", [123, True, False, ["alice"], {"u": "a"}])
def test_auth_rejects_non_string_username_and_password(
    error_client: FlaskClient, bad_value: object
) -> None:
    for path in ("/api/auth/register", "/api/auth/login"):
        r1 = error_client.post(
            path, json={"username": bad_value, "password": "password123"}
        )
        _assert_400_json(r1)

        r2 = error_client.post(
            path, json={"username": _unique_username(), "password": bad_value}
        )
        _assert_400_json(r2)


# --------------------------------------------------------------------------- #
# Boards field types
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad_name", [123, True, ["Board"], {"name": "Board"}])
def test_board_create_and_rename_reject_non_string_name(
    error_client: FlaskClient, bad_name: object
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)

    r_create = error_client.post(
        "/api/boards", json={"name": bad_name}, headers=_auth(token)
    )
    _assert_400_json(r_create)

    r_rename = error_client.patch(
        f"/api/boards/{board_id}", json={"name": bad_name}, headers=_auth(token)
    )
    _assert_400_json(r_rename)


# --------------------------------------------------------------------------- #
# Invalid coordinates across cards, notes, and batch positions
# --------------------------------------------------------------------------- #

_BAD_JSON_COORDS: list[str] = [
    '"abc"',
    "NaN",
    "Infinity",
    "-Infinity",
    "true",
    "false",
    "[]",
    "{}",
]


@pytest.mark.parametrize("coord_json", _BAD_JSON_COORDS)
def test_invalid_coordinates_rejected_across_cards_notes_and_positions(
    error_client: FlaskClient, coord_json: str
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    card_id = _create_card(error_client, token, board_id)
    note_id = _create_note(error_client, token, board_id)

    # JSON card create
    r = error_client.post(
        f"/api/boards/{board_id}/cards",
        data=f'{{"title": "C", "pos_x": {coord_json}}}',
        content_type="application/json",
        headers=_auth(token),
    )
    _assert_400_json(r)

    # JSON card update
    r = error_client.put(
        f"/api/cards/{card_id}",
        data=f'{{"pos_y": {coord_json}}}',
        content_type="application/json",
        headers=_auth(token),
    )
    _assert_400_json(r)

    # Note create
    r = error_client.post(
        f"/api/boards/{board_id}/notes",
        data=f'{{"content": "x", "pos_x": {coord_json}}}',
        content_type="application/json",
        headers=_auth(token),
    )
    _assert_400_json(r)

    # Note update
    r = error_client.put(
        f"/api/notes/{note_id}",
        data=f'{{"pos_y": {coord_json}}}',
        content_type="application/json",
        headers=_auth(token),
    )
    _assert_400_json(r)

    # Batch positions
    r = error_client.patch(
        f"/api/boards/{board_id}/positions",
        data=f'{{"cards": [{{"id": {card_id}, "pos_x": {coord_json}, "pos_y": 10}}]}}',
        content_type="application/json",
        headers=_auth(token),
    )
    _assert_400_json(r)


@pytest.mark.parametrize("bad_coord", ["not-a-number", "NaN", "Infinity", "-Infinity"])
def test_multipart_card_create_rejects_invalid_coordinates(
    error_client: FlaskClient, bad_coord: str
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    resp = error_client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": "Card", "pos_x": bad_coord},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    _assert_400_json(resp)


# --------------------------------------------------------------------------- #
# Card JSON validation (aligned with multipart rules)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "payload",
    [
        {"color": "#000000"},
        {"color": "red"},
        {"color": 123},
        {"color": True},
        {"title": ""},
        {"title": "   "},
        {"title": None},
        {"title": 123},
        {"title": ["T"]},
        {"description": 123},
        {"description": ["D"]},
        {"pin_position": "top"},
        {"pin_position": 1},
        {"inactive": "true"},
        {"inactive": 1},
        {"remove_image": "true"},
        {"remove_image": 1},
        {"z_index": True},
        {"z_index": "5"},
        {"z_index": 1.5},
    ],
)
def test_json_card_update_validates_fields(
    error_client: FlaskClient, payload: dict[str, object]
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    card_id = _create_card(error_client, token, board_id)

    resp = error_client.put(
        f"/api/cards/{card_id}", json=payload, headers=_auth(token)
    )
    _assert_400_json(resp)


def test_json_card_create_and_update_accept_valid_fields(
    client: FlaskClient,
) -> None:
    token, _ = _register(client)
    board_id = _create_board(client, token)

    create_resp = client.post(
        f"/api/boards/{board_id}/cards",
        json={
            "title": "  Suspect  ",
            "description": "  Details  ",
            "pos_x": 100,
            "pos_y": 200.5,
            "pin_position": "left",
            "inactive": True,
            "color": "#f5e6c8",
        },
        headers=_auth(token),
    )
    assert create_resp.status_code == 201
    created = cast("dict[str, object]", create_resp.get_json())
    assert created["title"] == "Suspect"
    assert created["description"] == "Details"
    assert created["color"] == "#f5e6c8"
    assert created["pin_position"] == "left"
    assert created["inactive"] is True

    card_id = cast("int", created["id"])
    # Clearing color with null and description with empty string works
    upd_resp = client.put(
        f"/api/cards/{card_id}",
        json={"color": None, "description": "   ", "remove_image": True},
        headers=_auth(token),
    )
    assert upd_resp.status_code == 200
    updated = cast("dict[str, object]", upd_resp.get_json())
    assert updated["color"] is None
    assert updated["description"] is None
    assert updated["image_path"] is None


# --------------------------------------------------------------------------- #
# Notes, collaborators, and feedback field types
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad_content", [123, True, ["a"], {"text": "a"}])
def test_note_create_and_update_reject_non_string_content(
    error_client: FlaskClient, bad_content: object
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    note_id = _create_note(error_client, token, board_id)

    r_create = error_client.post(
        f"/api/boards/{board_id}/notes",
        json={"content": bad_content},
        headers=_auth(token),
    )
    _assert_400_json(r_create)

    r_update = error_client.put(
        f"/api/notes/{note_id}",
        json={"content": bad_content},
        headers=_auth(token),
    )
    _assert_400_json(r_update)


def test_note_update_rejects_null_content(error_client: FlaskClient) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    note_id = _create_note(error_client, token, board_id)

    resp = error_client.put(
        f"/api/notes/{note_id}", json={"content": None}, headers=_auth(token)
    )
    _assert_400_json(resp)


@pytest.mark.parametrize(
    "payload",
    [
        {"username": 123},
        {"username": True},
        {"username": {"name": "alice"}},
        {"usernames": 123},
        {"usernames": True},
        {"usernames": ["alice", 42]},
    ],
)
def test_collaborators_reject_non_string_usernames(
    error_client: FlaskClient, payload: dict[str, object]
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)

    resp = error_client.post(
        f"/api/boards/{board_id}/collaborators",
        json=payload,
        headers=_auth(token),
    )
    _assert_400_json(resp)


@pytest.mark.parametrize(
    "payload",
    [
        {"type": 123, "title": "T", "description": "D"},
        {"type": ["bug"], "title": "T", "description": "D"},
        {"type": "bug", "title": 123, "description": "D"},
        {"type": "bug", "title": True, "description": "D"},
        {"type": "bug", "title": "T", "description": 123},
        {"type": "bug", "title": "T", "description": ["D"]},
    ],
)
def test_feedback_rejects_non_string_fields(
    error_client: FlaskClient, payload: dict[str, object]
) -> None:
    token, _ = _register(error_client)
    resp = error_client.post(
        "/api/feedback", json=payload, headers=_auth(token)
    )
    _assert_400_json(resp)


# --------------------------------------------------------------------------- #
# Unit tests for validation.py max_length & allow_str helpers
# --------------------------------------------------------------------------- #


def test_require_str_enforces_max_length() -> None:
    assert require_str({"name": "  abc  "}, "name", max_length=3) == "abc"
    with pytest.raises(InvalidRequestError, match="at most 3 characters"):
        require_str({"name": "abcd"}, "name", max_length=3)
    with pytest.raises(InvalidRequestError, match="Too long!"):
        require_str(
            {"name": "abcd"},
            "name",
            max_length=3,
            too_long_message="Too long!",
        )


def test_optional_str_enforces_max_length() -> None:
    assert optional_str({"desc": "abc"}, "desc", max_length=3) == "abc"
    assert optional_str({}, "desc", max_length=3) is None
    assert optional_str({"desc": None}, "desc", max_length=3) is None
    assert (
        optional_str({"desc": "   "}, "desc", strip=True, empty_to_none=True, max_length=1)
        is None
    )
    with pytest.raises(InvalidRequestError, match="at most 3 characters"):
        optional_str({"desc": "abcd"}, "desc", max_length=3)
    with pytest.raises(InvalidRequestError, match="Custom limit"):
        optional_str(
            {"desc": "abcd"},
            "desc",
            max_length=3,
            too_long_message="Custom limit",
        )


def test_parse_bool_allow_str() -> None:
    assert parse_bool("true", "inactive", allow_str=True) is True
    assert parse_bool("TRUE", "inactive", allow_str=True) is True
    assert parse_bool("false", "inactive", allow_str=True) is False
    assert parse_bool(True, "inactive", allow_str=True) is True
    with pytest.raises(InvalidRequestError):
        parse_bool("yes", "inactive", allow_str=True)
    with pytest.raises(InvalidRequestError):
        parse_bool("true", "inactive", allow_str=False)


# --------------------------------------------------------------------------- #
# Multipart card validation parity with JSON
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "form_data",
    [
        {"title": "Card", "color": "#000000"},
        {"title": "Card", "color": "red"},
        {"title": "Card", "pin_position": "top"},
        {"title": "Card", "pin_position": "bottom"},
        {"title": "Card", "inactive": "yes"},
        {"title": "Card", "inactive": "1"},
        {"title": "Card", "pos_y": "not-a-number"},
        {"title": "Card", "pos_y": "Infinity"},
        {"title": "   "},
    ],
)
def test_multipart_card_create_validates_fields(
    error_client: FlaskClient, form_data: dict[str, str]
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    resp = error_client.post(
        f"/api/boards/{board_id}/cards",
        data=form_data,
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    _assert_400_json(resp)


@pytest.mark.parametrize(
    "form_data",
    [
        {"title": "Card", "color": "#000000"},
        {"title": "Card", "color": "blue"},
        {"title": "Card", "pin_position": "top"},
        {"title": "Card", "inactive": "maybe"},
        {"title": "Card", "remove_image": "yes"},
        {"title": "Card", "pos_x": "not-a-number"},
        {"title": "Card", "pos_y": "NaN"},
        {"title": "   "},
    ],
)
def test_multipart_card_update_validates_fields(
    error_client: FlaskClient, form_data: dict[str, str]
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    card_id = _create_card(error_client, token, board_id)
    resp = error_client.put(
        f"/api/cards/{card_id}",
        data=form_data,
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    _assert_400_json(resp)


def test_multipart_card_create_and_update_preserve_form_semantics(
    client: FlaskClient,
) -> None:
    token, _ = _register(client)
    board_id = _create_board(client, token)

    # Empty optional strings fall back cleanly; valid string floats/bools parse.
    create_resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={
            "title": "  Lead  ",
            "description": "   ",
            "pos_x": "125.5",
            "pos_y": "",
            "pin_position": "",
            "inactive": "false",
            "color": "",
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert create_resp.status_code == 201
    created = cast("dict[str, object]", create_resp.get_json())
    assert created["title"] == "Lead"
    assert created["description"] is None
    assert created["pos_x"] == 125.5
    assert created["pos_y"] == 150.0
    assert created["pin_position"] == "center"
    assert created["inactive"] is False
    assert created["color"] is None

    card_id = cast("int", created["id"])
    # Update sets pin_position, inactive, color, and numeric string coordinates.
    upd_resp = client.put(
        f"/api/cards/{card_id}",
        data={
            "title": "Lead 2",
            "description": "Updated",
            "pos_x": "300.25",
            "pos_y": "400.75",
            "pin_position": "left",
            "inactive": "true",
            "color": "#f5e6c8",
        },
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert upd_resp.status_code == 200
    updated = cast("dict[str, object]", upd_resp.get_json())
    assert updated["pos_x"] == 300.25
    assert updated["pos_y"] == 400.75
    assert updated["pin_position"] == "left"
    assert updated["inactive"] is True
    assert updated["color"] == "#f5e6c8"

    # Omitting pin_position preserves it; omitting inactive resets to False (checkbox semantics);
    # empty color clears color to None.
    upd2_resp = client.put(
        f"/api/cards/{card_id}",
        data={"title": "Lead 3", "color": ""},
        content_type="multipart/form-data",
        headers=_auth(token),
    )
    assert upd2_resp.status_code == 200
    updated2 = cast("dict[str, object]", upd2_resp.get_json())
    assert updated2["pin_position"] == "left"
    assert updated2["inactive"] is False
    assert updated2["color"] is None


# --------------------------------------------------------------------------- #
# Server-side string length limits across endpoints
# --------------------------------------------------------------------------- #


def test_auth_enforces_username_and_password_max_lengths(
    error_client: FlaskClient,
) -> None:
    too_long_user = "u" * (USERNAME_MAX_LEN + 1)
    too_long_pass = "p" * (PASSWORD_MAX_LEN + 1)
    for path in ("/api/auth/register", "/api/auth/login"):
        r1 = error_client.post(
            path, json={"username": too_long_user, "password": "password123"}
        )
        _assert_400_json(r1)
        r2 = error_client.post(
            path, json={"username": _unique_username(), "password": too_long_pass}
        )
        _assert_400_json(r2)

    # Exact max lengths are accepted on registration.
    exact_user = ("u" * (USERNAME_MAX_LEN - 8)) + uuid.uuid4().hex[:8]
    exact_pass = "p" * PASSWORD_MAX_LEN
    ok = error_client.post(
        "/api/auth/register", json={"username": exact_user, "password": exact_pass}
    )
    assert ok.status_code == 201


def test_board_name_enforces_max_length(error_client: FlaskClient) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token, name="b" * BOARD_NAME_MAX_LEN)

    r_create = error_client.post(
        "/api/boards",
        json={"name": "b" * (BOARD_NAME_MAX_LEN + 1)},
        headers=_auth(token),
    )
    _assert_400_json(r_create)

    r_rename = error_client.patch(
        f"/api/boards/{board_id}",
        json={"name": "b" * (BOARD_NAME_MAX_LEN + 1)},
        headers=_auth(token),
    )
    _assert_400_json(r_rename)


def test_card_title_and_description_enforce_max_length_json_and_multipart(
    error_client: FlaskClient,
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    card_id = _create_card(error_client, token, board_id)

    long_title = "t" * (CARD_TITLE_MAX_LEN + 1)
    long_desc = "d" * (CARD_DESCRIPTION_MAX_LEN + 1)

    # JSON create
    _assert_400_json(
        error_client.post(
            f"/api/boards/{board_id}/cards",
            json={"title": long_title},
            headers=_auth(token),
        )
    )
    _assert_400_json(
        error_client.post(
            f"/api/boards/{board_id}/cards",
            json={"title": "OK", "description": long_desc},
            headers=_auth(token),
        )
    )

    # Multipart create
    _assert_400_json(
        error_client.post(
            f"/api/boards/{board_id}/cards",
            data={"title": long_title},
            content_type="multipart/form-data",
            headers=_auth(token),
        )
    )
    _assert_400_json(
        error_client.post(
            f"/api/boards/{board_id}/cards",
            data={"title": "OK", "description": long_desc},
            content_type="multipart/form-data",
            headers=_auth(token),
        )
    )

    # JSON update
    _assert_400_json(
        error_client.put(
            f"/api/cards/{card_id}",
            json={"title": long_title},
            headers=_auth(token),
        )
    )
    _assert_400_json(
        error_client.put(
            f"/api/cards/{card_id}",
            json={"description": long_desc},
            headers=_auth(token),
        )
    )

    # Multipart update
    _assert_400_json(
        error_client.put(
            f"/api/cards/{card_id}",
            data={"title": long_title},
            content_type="multipart/form-data",
            headers=_auth(token),
        )
    )
    _assert_400_json(
        error_client.put(
            f"/api/cards/{card_id}",
            data={"title": "OK", "description": long_desc},
            content_type="multipart/form-data",
            headers=_auth(token),
        )
    )

    # Exact boundaries accepted
    ok_resp = error_client.post(
        f"/api/boards/{board_id}/cards",
        json={
            "title": "t" * CARD_TITLE_MAX_LEN,
            "description": "d" * CARD_DESCRIPTION_MAX_LEN,
        },
        headers=_auth(token),
    )
    assert ok_resp.status_code == 201


def test_note_content_enforces_max_length(error_client: FlaskClient) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    note_id = _create_note(
        error_client, token, board_id, content="n" * NOTE_CONTENT_MAX_LEN
    )

    long_content = "n" * (NOTE_CONTENT_MAX_LEN + 1)
    _assert_400_json(
        error_client.post(
            f"/api/boards/{board_id}/notes",
            json={"content": long_content},
            headers=_auth(token),
        )
    )
    _assert_400_json(
        error_client.put(
            f"/api/notes/{note_id}",
            json={"content": long_content},
            headers=_auth(token),
        )
    )


def test_collaborators_enforces_username_max_length(
    error_client: FlaskClient,
) -> None:
    token, _ = _register(error_client)
    board_id = _create_board(error_client, token)
    resp = error_client.post(
        f"/api/boards/{board_id}/collaborators",
        json={"username": "u" * (USERNAME_MAX_LEN + 1)},
        headers=_auth(token),
    )
    _assert_400_json(resp)
