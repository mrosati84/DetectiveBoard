"""Tests for bounded and SQL-batched board position updates."""

from __future__ import annotations

import uuid
from typing import Any

from flask.testing import FlaskClient
from sqlalchemy import event

from detectiveboard.config import MAX_BATCH_POSITION_ITEMS
from detectiveboard.database import db_session, get_engine
from detectiveboard.models import Card, Note
from tests.auth_helpers import auth_cookie_header, extract_auth_cookie


def _auth(token: str) -> dict[str, str]:
    return auth_cookie_header(token)


def _register(client: FlaskClient, prefix: str = "bp") -> str:
    username = f"{prefix}_{uuid.uuid4().hex[:10]}"
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return extract_auth_cookie(resp)


def _create_board(client: FlaskClient, token: str, name: str = "Board") -> int:
    resp = client.post("/api/boards", json={"name": name}, headers=_auth(token))
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return int(resp.get_json()["id"])


def _seed_items(
    board_id: int, num_cards: int, num_notes: int
) -> tuple[list[int], list[int]]:
    """Bulk-insert cards and notes directly for fast test setup."""
    card_ids: list[int] = []
    note_ids: list[int] = []
    with db_session() as session:
        cards = [
            Card(
                board_id=board_id,
                title=f"Card {i}",
                pos_x=float(i * 10),
                pos_y=float(i * 5),
                z_index=i + 1,
            )
            for i in range(num_cards)
        ]
        notes = [
            Note(
                board_id=board_id,
                content=f"Note {i}",
                pos_x=float(i * 10),
                pos_y=float(i * 5),
                z_index=num_cards + i + 1,
            )
            for i in range(num_notes)
        ]
        session.add_all(cards)
        session.add_all(notes)
        session.flush()
        card_ids = [c.id for c in cards]
        note_ids = [n.id for n in notes]
        session.commit()
    return card_ids, note_ids


def test_batch_positions_rejects_cards_exceeding_max_limit(
    client: FlaskClient,
) -> None:
    token = _register(client, "limit_cards")
    board_id = _create_board(client, token)
    card_ids, _ = _seed_items(board_id, num_cards=2, num_notes=0)

    oversized_cards = [
        {"id": card_ids[0], "pos_x": 999.0, "pos_y": 888.0}
        for _ in range(MAX_BATCH_POSITION_ITEMS + 1)
    ]
    resp = client.patch(
        f"/api/boards/{board_id}/positions",
        json={"cards": oversized_cards},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    body = resp.get_json()
    assert isinstance(body, dict)
    assert isinstance(body.get("error"), str)
    assert str(MAX_BATCH_POSITION_ITEMS) in body["error"]

    # DB must remain untouched
    board = client.get(f"/api/boards/{board_id}", headers=_auth(token)).get_json()
    cards_by_id = {c["id"]: c for c in board["cards"]}
    assert cards_by_id[card_ids[0]]["pos_x"] == 0.0
    assert cards_by_id[card_ids[0]]["pos_y"] == 0.0


def test_batch_positions_rejects_notes_exceeding_max_limit(
    client: FlaskClient,
) -> None:
    token = _register(client, "limit_notes")
    board_id = _create_board(client, token)
    _, note_ids = _seed_items(board_id, num_cards=0, num_notes=1)

    oversized_notes = [
        {"id": note_ids[0], "pos_x": 500.0, "pos_y": 600.0}
        for _ in range(MAX_BATCH_POSITION_ITEMS + 1)
    ]
    resp = client.patch(
        f"/api/boards/{board_id}/positions",
        json={"notes": oversized_notes},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    body = resp.get_json()
    assert isinstance(body, dict) and isinstance(body.get("error"), str)

    board = client.get(f"/api/boards/{board_id}", headers=_auth(token)).get_json()
    assert board["notes"][0]["pos_x"] == 0.0
    assert board["notes"][0]["pos_y"] == 0.0


def test_batch_positions_rejects_combined_cards_and_notes_exceeding_max_limit(
    client: FlaskClient,
) -> None:
    token = _register(client, "limit_combined")
    board_id = _create_board(client, token)
    card_ids, note_ids = _seed_items(board_id, num_cards=1, num_notes=1)

    half = MAX_BATCH_POSITION_ITEMS // 2
    cards_payload = [
        {"id": card_ids[0], "pos_x": 111.0, "pos_y": 222.0} for _ in range(half + 1)
    ]
    notes_payload = [
        {"id": note_ids[0], "pos_x": 333.0, "pos_y": 444.0}
        for _ in range(MAX_BATCH_POSITION_ITEMS - half)
    ]
    assert len(cards_payload) + len(notes_payload) == MAX_BATCH_POSITION_ITEMS + 1

    resp = client.patch(
        f"/api/boards/{board_id}/positions",
        json={"cards": cards_payload, "notes": notes_payload},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    body = resp.get_json()
    assert isinstance(body, dict) and isinstance(body.get("error"), str)
    assert str(MAX_BATCH_POSITION_ITEMS) in body["error"]

    board = client.get(f"/api/boards/{board_id}", headers=_auth(token)).get_json()
    assert board["cards"][0]["pos_x"] == 0.0
    assert board["notes"][0]["pos_x"] == 0.0


def test_batch_positions_allows_exact_max_limit_and_isolates_boards(
    client: FlaskClient,
) -> None:
    token = _register(client, "exact_limit")
    board_a = _create_board(client, token, "Board A")
    board_b = _create_board(client, token, "Board B")

    half = MAX_BATCH_POSITION_ITEMS // 2
    num_cards = half
    num_notes = MAX_BATCH_POSITION_ITEMS - half

    card_ids_a, note_ids_a = _seed_items(
        board_a, num_cards=num_cards - 1, num_notes=num_notes - 1
    )
    foreign_cards_b, foreign_notes_b = _seed_items(board_b, num_cards=1, num_notes=1)

    # Exact MAX_BATCH_POSITION_ITEMS total, including 1 foreign card + 1 foreign note
    cards_payload = [
        {"id": cid, "pos_x": 100.0 + idx, "pos_y": 200.0 + idx}
        for idx, cid in enumerate(card_ids_a)
    ] + [{"id": foreign_cards_b[0], "pos_x": 9999.0, "pos_y": 9999.0}]
    notes_payload = [
        {"id": nid, "pos_x": 300.0 + idx, "pos_y": 400.0 + idx}
        for idx, nid in enumerate(note_ids_a)
    ] + [{"id": foreign_notes_b[0], "pos_x": 8888.0, "pos_y": 8888.0}]
    assert len(cards_payload) + len(notes_payload) == MAX_BATCH_POSITION_ITEMS

    resp = client.patch(
        f"/api/boards/{board_a}/positions",
        json={"cards": cards_payload, "notes": notes_payload},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert len(body["cards"]) == len(card_ids_a)
    assert len(body["notes"]) == len(note_ids_a)

    # Verify board A items updated accurately
    board_a_data = client.get(f"/api/boards/{board_a}", headers=_auth(token)).get_json()
    cards_a_by_id = {c["id"]: c for c in board_a_data["cards"]}
    notes_a_by_id = {n["id"]: n for n in board_a_data["notes"]}
    for idx, cid in enumerate(card_ids_a):
        assert cards_a_by_id[cid]["pos_x"] == 100.0 + idx
        assert cards_a_by_id[cid]["pos_y"] == 200.0 + idx
    for idx, nid in enumerate(note_ids_a):
        assert notes_a_by_id[nid]["pos_x"] == 300.0 + idx
        assert notes_a_by_id[nid]["pos_y"] == 400.0 + idx

    # Verify board B foreign items remain untouched
    board_b_data = client.get(f"/api/boards/{board_b}", headers=_auth(token)).get_json()
    assert board_b_data["cards"][0]["pos_x"] == 0.0
    assert board_b_data["cards"][0]["pos_y"] == 0.0
    assert board_b_data["notes"][0]["pos_x"] == 0.0
    assert board_b_data["notes"][0]["pos_y"] == 0.0


def test_batch_positions_partial_z_index_and_duplicate_ids_last_write_wins(
    client: FlaskClient,
) -> None:
    token = _register(client, "dedupe_z")
    board_id = _create_board(client, token)
    card_ids, note_ids = _seed_items(board_id, num_cards=2, num_notes=2)

    resp = client.patch(
        f"/api/boards/{board_id}/positions",
        json={
            "cards": [
                {"id": card_ids[0], "pos_x": 10.0, "pos_y": 20.0, "z_index": 50},
                # card_ids[1] omits z_index -> must keep its existing z_index (2)
                {"id": card_ids[1], "pos_x": 30.0, "pos_y": 40.0},
                # Duplicate card_ids[0] without z_index -> updates pos_x/pos_y, keeps z_index=50
                {"id": card_ids[0], "pos_x": 77.5, "pos_y": 88.5},
            ],
            "notes": [
                {"id": note_ids[0], "pos_x": 1.0, "pos_y": 2.0, "z_index": 60},
                # Duplicate note_ids[0] with new z_index -> overwrites all fields
                {"id": note_ids[0], "pos_x": 55.0, "pos_y": 66.0, "z_index": 99},
                # note_ids[1] omits z_index -> must keep its existing z_index (4)
                {"id": note_ids[1], "pos_x": 12.0, "pos_y": 34.0},
            ],
        },
        headers=_auth(token),
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert [c["id"] for c in body["cards"]] == card_ids
    assert [n["id"] for n in body["notes"]] == note_ids

    cards_by_id = {c["id"]: c for c in body["cards"]}
    notes_by_id = {n["id"]: n for n in body["notes"]}
    assert cards_by_id[card_ids[0]]["pos_x"] == 77.5
    assert cards_by_id[card_ids[0]]["pos_y"] == 88.5
    assert cards_by_id[card_ids[0]]["z_index"] == 50
    assert cards_by_id[card_ids[1]]["pos_x"] == 30.0
    assert cards_by_id[card_ids[1]]["pos_y"] == 40.0
    assert cards_by_id[card_ids[1]]["z_index"] == 2

    assert notes_by_id[note_ids[0]]["pos_x"] == 55.0
    assert notes_by_id[note_ids[0]]["pos_y"] == 66.0
    assert notes_by_id[note_ids[0]]["z_index"] == 99
    assert notes_by_id[note_ids[1]]["pos_x"] == 12.0
    assert notes_by_id[note_ids[1]]["pos_y"] == 34.0
    assert notes_by_id[note_ids[1]]["z_index"] == 4


def test_batch_positions_uses_constant_number_of_update_queries(
    client: FlaskClient,
) -> None:
    token = _register(client, "query_count")
    board_id = _create_board(client, token)
    card_ids, note_ids = _seed_items(board_id, num_cards=20, num_notes=15)

    executed_sql: list[str] = []

    def _capture_sql(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        executed_sql.append(statement)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", _capture_sql)
    try:
        resp = client.patch(
            f"/api/boards/{board_id}/positions",
            json={
                "cards": [
                    {
                        "id": cid,
                        "pos_x": 500.0 + i,
                        "pos_y": 600.0 + i,
                        "z_index": 100 + i,
                    }
                    for i, cid in enumerate(card_ids)
                ],
                "notes": [
                    {
                        "id": nid,
                        "pos_x": 700.0 + i,
                        "pos_y": 800.0 + i,
                        "z_index": 200 + i,
                    }
                    for i, nid in enumerate(note_ids)
                ],
            },
            headers=_auth(token),
        )
    finally:
        event.remove(engine, "before_cursor_execute", _capture_sql)

    assert resp.status_code == 200
    body = resp.get_json()
    assert len(body["cards"]) == 20
    assert len(body["notes"]) == 15

    update_statements = [
        stmt for stmt in executed_sql if stmt.lstrip().upper().startswith("UPDATE")
    ]
    assert len(update_statements) == 2, (
        f"Expected 2 batched UPDATE statements (cards + notes), "
        f"got {len(update_statements)}"
    )

    # Also verify single-type batch issues only 1 UPDATE statement
    executed_sql.clear()
    event.listen(engine, "before_cursor_execute", _capture_sql)
    try:
        resp_cards_only = client.patch(
            f"/api/boards/{board_id}/positions",
            json={
                "cards": [
                    {"id": cid, "pos_x": 10.0 + i, "pos_y": 20.0 + i}
                    for i, cid in enumerate(card_ids)
                ],
            },
            headers=_auth(token),
        )
    finally:
        event.remove(engine, "before_cursor_execute", _capture_sql)

    assert resp_cards_only.status_code == 200
    cards_only_updates = [
        stmt for stmt in executed_sql if stmt.lstrip().upper().startswith("UPDATE")
    ]
    assert len(cards_only_updates) == 1
