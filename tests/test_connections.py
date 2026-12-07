"""Regression tests for connection integrity and input validation."""

from typing import cast

import pytest
from flask.testing import FlaskClient

from detectiveboard.blueprints import connections as connections_bp
from detectiveboard.database import db_session
from detectiveboard.services import connections as connections_service


def _register(client: FlaskClient, username: str) -> tuple[str, int]:
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert resp.status_code == 201
    token = cast("str", resp.get_json()["token"])
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return token, cast("int", me.get_json()["id"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_board(client: FlaskClient, token: str, name: str = "Board") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_auth(token))
    assert resp.status_code == 201
    return cast("int", resp.get_json()["id"])


def _create_card(
    client: FlaskClient, token: str, board_id: int, title: str = "Card"
) -> int:
    resp = client.post(
        f"/api/boards/{board_id}/cards",
        data={"title": title},
        headers=_auth(token),
    )
    assert resp.status_code == 201
    return cast("int", resp.get_json()["id"])


def test_post_rejects_self_connection(client: FlaskClient) -> None:
    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)
    card_id = _create_card(client, token, board_id, "Solo")

    resp = client.post(
        "/api/connections",
        json={"card_id_1": card_id, "card_id_2": card_id},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "Cannot connect a card to itself"}

    board = client.get(f"/api/boards/{board_id}", headers=_auth(token))
    assert board.status_code == 200
    assert board.get_json()["connections"] == []


def test_post_rejects_cross_board_connection_same_owner(client: FlaskClient) -> None:
    token, _ = _register(client, "alice")
    board_a = _create_board(client, token, "Board A")
    board_b = _create_board(client, token, "Board B")
    card_a = _create_card(client, token, board_a, "Card A")
    card_b = _create_card(client, token, board_b, "Card B")

    resp = client.post(
        "/api/connections",
        json={"card_id_1": card_a, "card_id_2": card_b},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "Cards must belong to the same board"}

    for board_id in (board_a, board_b):
        board = client.get(f"/api/boards/{board_id}", headers=_auth(token))
        assert board.status_code == 200
        assert board.get_json()["connections"] == []


def test_post_rejects_cross_board_connection_with_collaborator_board(
    client: FlaskClient,
) -> None:
    owner_token, _ = _register(client, "owner")
    collab_token, _ = _register(client, "collab")

    shared_board = _create_board(client, owner_token, "Shared")
    add_res = client.post(
        f"/api/boards/{shared_board}/collaborators",
        json={"usernames": ["collab"]},
        headers=_auth(owner_token),
    )
    assert add_res.status_code == 201
    shared_card = _create_card(client, owner_token, shared_board, "Shared Card")

    own_board = _create_board(client, collab_token, "Collab Own")
    own_card = _create_card(client, collab_token, own_board, "Own Card")

    resp = client.post(
        "/api/connections",
        json={"card_id_1": shared_card, "card_id_2": own_card},
        headers=_auth(collab_token),
    )
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "Cards must belong to the same board"}


@pytest.mark.parametrize("method", ["POST", "DELETE"])
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"card_id_1": 1},
        {"card_id_2": 2},
        {"card_id_1": None, "card_id_2": 2},
        {"card_id_1": 1, "card_id_2": None},
        {"card_id_1": None, "card_id_2": None},
    ],
)
def test_missing_or_null_card_ids_return_400(
    client: FlaskClient, method: str, payload: dict[str, object]
) -> None:
    token, _ = _register(client, "alice")
    resp = client.open(
        "/api/connections", method=method, json=payload, headers=_auth(token)
    )
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "Both card IDs are required"}


@pytest.mark.parametrize("method", ["POST", "DELETE"])
def test_missing_json_body_returns_400(client: FlaskClient, method: str) -> None:
    token, _ = _register(client, "alice")
    resp = client.open("/api/connections", method=method, headers=_auth(token))
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "Both card IDs are required"}


@pytest.mark.parametrize("method", ["POST", "DELETE"])
@pytest.mark.parametrize(
    "invalid_value",
    [
        True,
        False,
        0,
        -1,
        -99,
        1.5,
        "1",
        "",
        [],
        {},
    ],
)
def test_invalid_card_id_types_and_values_return_400(
    client: FlaskClient, method: str, invalid_value: object
) -> None:
    token, _ = _register(client, "alice")
    for payload in (
        {"card_id_1": invalid_value, "card_id_2": 2},
        {"card_id_1": 1, "card_id_2": invalid_value},
    ):
        resp = client.open(
            "/api/connections", method=method, json=payload, headers=_auth(token)
        )
        assert resp.status_code == 400
        body = resp.get_json()
        assert isinstance(body, dict)
        assert "error" in body


def test_valid_same_board_connection_create_delete_and_realtime_events(
    client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    emitted: list[tuple[int, str, dict[str, object]]] = []

    def _capture(board_id: int, event: str, payload: dict[str, object]) -> None:
        emitted.append((board_id, event, payload))

    monkeypatch.setattr(connections_bp, "emit_board_event", _capture)

    token, _ = _register(client, "alice")
    board_id = _create_board(client, token)
    card_a = _create_card(client, token, board_id, "A")
    card_b = _create_card(client, token, board_id, "B")

    create_resp = client.post(
        "/api/connections",
        json={"card_id_1": card_b, "card_id_2": card_a},
        headers=_auth(token),
    )
    assert create_resp.status_code == 201
    created = create_resp.get_json()
    assert created["card_id_1"] == min(card_a, card_b)
    assert created["card_id_2"] == max(card_a, card_b)
    assert len(emitted) == 1
    assert emitted[0][0] == board_id
    assert emitted[0][1] == "connection:created"
    assert emitted[0][2] == {"board_id": board_id, "connection": created}

    delete_resp = client.delete(
        "/api/connections",
        json={"card_id_1": card_b, "card_id_2": card_a},
        headers=_auth(token),
    )
    assert delete_resp.status_code == 200
    assert delete_resp.get_json() == {"success": True}
    assert len(emitted) == 2
    assert emitted[1][0] == board_id
    assert emitted[1][1] == "connection:deleted"
    assert emitted[1][2] == {
        "board_id": board_id,
        "connection_id": created["id"],
        "card_id_1": min(card_a, card_b),
        "card_id_2": max(card_a, card_b),
    }


def test_unauthorized_and_nonexistent_cards_return_404(client: FlaskClient) -> None:
    alice_token, _ = _register(client, "alice")
    bob_token, _ = _register(client, "bob")

    alice_board = _create_board(client, alice_token, "Alice")
    alice_card_1 = _create_card(client, alice_token, alice_board, "A1")
    alice_card_2 = _create_card(client, alice_token, alice_board, "A2")

    bob_board = _create_board(client, bob_token, "Bob")
    bob_card = _create_card(client, bob_token, bob_board, "B1")

    # Nonexistent cards
    for method in ("POST", "DELETE"):
        resp = client.open(
            "/api/connections",
            method=method,
            json={"card_id_1": 999998, "card_id_2": 999999},
            headers=_auth(alice_token),
        )
        assert resp.status_code == 404
        assert resp.get_json() == {"error": "Card not found"}

    # Bob cannot connect Alice's cards
    resp = client.post(
        "/api/connections",
        json={"card_id_1": alice_card_1, "card_id_2": alice_card_2},
        headers=_auth(bob_token),
    )
    assert resp.status_code == 404
    assert resp.get_json() == {"error": "Card not found"}

    # Alice cannot connect her card to Bob's card (404, not 400)
    resp = client.post(
        "/api/connections",
        json={"card_id_1": alice_card_1, "card_id_2": bob_card},
        headers=_auth(alice_token),
    )
    assert resp.status_code == 404
    assert resp.get_json() == {"error": "Card not found"}

    # Bob cannot delete Alice's connection
    created = client.post(
        "/api/connections",
        json={"card_id_1": alice_card_1, "card_id_2": alice_card_2},
        headers=_auth(alice_token),
    )
    assert created.status_code == 201
    resp = client.delete(
        "/api/connections",
        json={"card_id_1": alice_card_1, "card_id_2": alice_card_2},
        headers=_auth(bob_token),
    )
    assert resp.status_code == 404
    assert resp.get_json() == {"error": "Card not found"}


def test_service_layer_enforces_same_board_and_no_self_loop(
    client: FlaskClient,
) -> None:
    token, _ = _register(client, "alice")
    board_a = _create_board(client, token, "A")
    board_b = _create_board(client, token, "B")
    card_a = _create_card(client, token, board_a, "CA")
    card_b = _create_card(client, token, board_b, "CB")

    with db_session() as session:
        with pytest.raises(ValueError, match="Cannot connect a card to itself"):
            connections_service.create_connection(session, card_a, card_a)

        with pytest.raises(ValueError, match="Cards must belong to the same board"):
            connections_service.create_connection(session, card_a, card_b)
