"""Tests for realtime session store abstraction, Redis backend, and scaling guards."""

from __future__ import annotations

import logging
import sys
import types
from typing import cast

import pytest
from flask.testing import FlaskClient
from flask_socketio import SocketIO

import detectiveboard as detectiveboard_pkg
from app import app
from detectiveboard import create_app
from detectiveboard.extensions import socketio
from detectiveboard.realtime import (
    ClientSession,
    configure_realtime_store,
    evict_user_from_board,
    get_board_presence,
    get_session,
    get_store,
    set_store,
)
from detectiveboard.realtime_store import (
    InMemoryRealtimeStore,
    RealtimeStateStore,
    RedisRealtimeStore,
)


class FakeRedisClient:
    """Minimal in-memory Redis double implementing the hash/set/TTL commands."""

    def __init__(self, *, decode_responses: bool = True) -> None:
        self.decode_responses = decode_responses
        self.hashes: dict[str, dict[str, str]] = {}
        self.sets: dict[str, set[str]] = {}
        self.ttls: dict[str, int] = {}

    def _encode(self, value: str) -> object:
        return value if self.decode_responses else value.encode("utf-8")

    def hset(self, name: str, mapping: dict[str, str]) -> int:
        bucket = self.hashes.setdefault(name, {})
        for k, v in mapping.items():
            bucket[str(k)] = str(v)
        return len(mapping)

    def hgetall(self, name: str) -> dict[object, object]:
        bucket = self.hashes.get(name)
        if not bucket:
            return {}
        return {self._encode(k): self._encode(v) for k, v in bucket.items()}

    def expire(self, name: str, time: int) -> bool:
        if name in self.hashes or name in self.sets:
            self.ttls[name] = time
            return True
        return False

    def delete(self, *names: str) -> int:
        removed = 0
        for name in names:
            if name in self.hashes:
                del self.hashes[name]
                removed += 1
            if name in self.sets:
                del self.sets[name]
                removed += 1
            self.ttls.pop(name, None)
        return removed

    def sadd(self, name: str, *values: str) -> int:
        bucket = self.sets.setdefault(name, set())
        before = len(bucket)
        for v in values:
            bucket.add(str(v))
        return len(bucket) - before

    def srem(self, name: str, *values: str) -> int:
        bucket = self.sets.get(name)
        if not bucket:
            return 0
        removed = 0
        for v in values:
            if str(v) in bucket:
                bucket.remove(str(v))
                removed += 1
        return removed

    def smembers(self, name: str) -> set[object]:
        bucket = self.sets.get(name, set())
        return {self._encode(v) for v in bucket}


# ---------------------------------------------------------------------------
# Store contract tests (parametrized across InMemory and Redis backends)
# ---------------------------------------------------------------------------


def _make_store(backend: str) -> RealtimeStateStore:
    if backend == "memory":
        return InMemoryRealtimeStore()
    if backend == "redis_str":
        return RedisRealtimeStore(FakeRedisClient(decode_responses=True))
    if backend == "redis_bytes":
        return RedisRealtimeStore(FakeRedisClient(decode_responses=False))
    raise AssertionError(f"Unknown backend: {backend}")


@pytest.mark.parametrize("backend", ["memory", "redis_str", "redis_bytes"])
def test_store_session_lifecycle_and_eviction(backend: str) -> None:
    store = _make_store(backend)

    # Connect two tabs for user 1 and one tab for user 2
    store.add_session(ClientSession(sid="s1", user_id=1, username="alice"))
    store.add_session(ClientSession(sid="s2", user_id=1, username="alice"))
    store.add_session(ClientSession(sid="s3", user_id=2, username="bob"))

    assert sorted(store.get_user_sids(1)) == ["s1", "s2"]
    assert store.get_user_sids(2) == ["s3"]
    assert store.get_session("missing") is None

    # Join board 10
    assert store.set_session_board("s1", 10) is not None
    assert store.set_session_board("s2", 10) is not None
    assert store.set_session_board("s3", 10) is not None
    assert store.set_session_board("missing", 10) is None

    assert len(store.get_board_sessions(10)) == 3
    assert store.user_has_session_on_board(1, 10) is True
    assert store.user_has_session_on_board(2, 10) is True
    assert store.user_has_session_on_board(3, 10) is False

    # Switch tab s1 to board 20
    switched = store.set_session_board("s1", 20)
    assert switched is not None and switched.board_id == 20
    assert {s.sid for s in store.get_board_sessions(10)} == {"s2", "s3"}
    assert {s.sid for s in store.get_board_sessions(20)} == {"s1"}
    assert store.user_has_session_on_board(1, 10) is True

    # Evict user 1 from board 10 (only s2 is on board 10; s1 stays on board 20)
    evicted = store.evict_user_from_board(1, 10)
    assert [s.sid for s in evicted] == ["s2"]
    s2 = store.get_session("s2")
    assert s2 is not None and s2.board_id is None
    assert store.user_has_session_on_board(1, 10) is False
    assert store.user_has_session_on_board(1, 20) is True

    # Evict entire board 10 (removes bob's s3)
    board_evicted = store.evict_board(10)
    assert [s.sid for s in board_evicted] == ["s3"]
    assert store.get_board_sessions(10) == []
    s3 = store.get_session("s3")
    assert s3 is not None and s3.board_id is None

    # Disconnect removes session and returns prior state
    removed = store.remove_session("s1")
    assert removed is not None
    assert removed.user_id == 1
    assert removed.board_id == 20
    assert store.get_session("s1") is None
    assert store.get_board_sessions(20) == []
    assert store.get_user_sids(1) == ["s2"]

    # Clear wipes all remaining state
    store.clear()
    assert store.get_session("s2") is None
    assert store.get_session("s3") is None
    assert store.get_user_sids(1) == []
    assert store.get_user_sids(2) == []


# ---------------------------------------------------------------------------
# Cross-worker scaling simulation via shared Redis backend
# ---------------------------------------------------------------------------


def test_redis_store_shares_presence_and_eviction_across_workers() -> None:
    shared_redis = FakeRedisClient()
    worker_a = RedisRealtimeStore(shared_redis)
    worker_b = RedisRealtimeStore(shared_redis)

    # Alice connects on Worker A, Bob connects on Worker B
    worker_a.add_session(ClientSession(sid="a-sid", user_id=10, username="alice"))
    worker_a.set_session_board("a-sid", 42)

    worker_b.add_session(ClientSession(sid="b-sid", user_id=20, username="bob"))
    worker_b.set_session_board("b-sid", 42)

    # Both workers observe the complete cross-worker presence on board 42
    assert {s.user_id for s in worker_a.get_board_sessions(42)} == {10, 20}
    assert {s.user_id for s in worker_b.get_board_sessions(42)} == {10, 20}

    # Worker B handles a REST revoke for Alice (connected to Worker A)
    evicted = worker_b.evict_user_from_board(10, 42)
    assert [s.sid for s in evicted] == ["a-sid"]

    # Worker A immediately sees Alice is no longer on board 42
    alice_on_a = worker_a.get_session("a-sid")
    assert alice_on_a is not None
    assert alice_on_a.board_id is None
    assert {s.user_id for s in worker_a.get_board_sessions(42)} == {20}

    # Worker A disconnects Bob (or closes the board) -> Worker B sees empty board
    worker_a.evict_board(42)
    assert worker_b.get_board_sessions(42) == []
    bob_on_b = worker_b.get_session("b-sid")
    assert bob_on_b is not None and bob_on_b.board_id is None


def test_redis_store_applies_ttl_and_prunes_expired_sessions() -> None:
    fake_redis = FakeRedisClient()
    store = RedisRealtimeStore(fake_redis, session_ttl_seconds=120)

    store.add_session(ClientSession(sid="alive", user_id=1, username="alice", board_id=7))
    store.add_session(ClientSession(sid="crashed", user_id=2, username="bob", board_id=7))

    assert fake_redis.ttls["detectiveboard:rt:session:alive"] == 120
    assert fake_redis.ttls["detectiveboard:rt:session:crashed"] == 120

    # Simulate TTL expiration of crashed worker's session hash while sets still reference it
    del fake_redis.hashes["detectiveboard:rt:session:crashed"]

    # Reading board sessions and user sids lazily prunes the expired sid
    sessions = store.get_board_sessions(7)
    assert [s.sid for s in sessions] == ["alive"]
    assert "crashed" not in fake_redis.sets["detectiveboard:rt:board:7:sids"]

    assert store.get_user_sids(2) == []
    assert "crashed" not in fake_redis.sets["detectiveboard:rt:user:2:sids"]


# ---------------------------------------------------------------------------
# Startup configuration & scaling guards
# ---------------------------------------------------------------------------


def test_default_app_uses_memory_realtime_backend() -> None:
    assert app.config["REALTIME_STATE_BACKEND"] == "memory"
    assert isinstance(get_store(), InMemoryRealtimeStore)


def test_configure_realtime_store_fails_fast_when_redis_url_set_without_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_store = get_store()
    # Ensure `import redis` fails even if redis is installed in some environments.
    monkeypatch.setitem(sys.modules, "redis", None)
    try:
        with pytest.raises(RuntimeError, match="REDIS_URL is configured"):
            configure_realtime_store("redis://localhost:6379/0")
    finally:
        set_store(original_store)


def test_create_app_fails_fast_when_redis_url_set_without_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_store = get_store()
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setitem(sys.modules, "redis", None)
    monkeypatch.setattr(detectiveboard_pkg, "socketio", SocketIO())
    monkeypatch.setattr(detectiveboard_pkg, "register_realtime_handlers", lambda: None)
    try:
        with pytest.raises(RuntimeError, match="REDIS_URL is configured"):
            create_app()
    finally:
        set_store(original_store)


def test_configure_realtime_store_uses_redis_when_package_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_store = get_store()
    captured: dict[str, object] = {}
    fake_client = FakeRedisClient()

    fake_redis_mod = types.ModuleType("redis")

    def fake_from_url(url: str, *, decode_responses: bool = False) -> FakeRedisClient:
        captured["url"] = url
        captured["decode_responses"] = decode_responses
        return fake_client

    fake_redis_mod.from_url = fake_from_url  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "redis", fake_redis_mod)

    try:
        backend = configure_realtime_store("redis://redis.internal:6379/1")
        assert backend == "redis"
        assert isinstance(get_store(), RedisRealtimeStore)
        assert captured == {
            "url": "redis://redis.internal:6379/1",
            "decode_responses": True,
        }
    finally:
        set_store(original_store)


def test_configure_realtime_store_warns_when_web_concurrency_gt_1_without_redis(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    original_store = get_store()
    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    try:
        with caplog.at_level(logging.WARNING, logger="detectiveboard.realtime"):
            backend = configure_realtime_store(None)
        assert backend == "memory"
        assert any(
            "WEB_CONCURRENCY=4" in record.message and "REDIS_URL" in record.message
            for record in caplog.records
        )
    finally:
        set_store(original_store)


# ---------------------------------------------------------------------------
# End-to-end Socket.IO integration with RedisRealtimeStore
# ---------------------------------------------------------------------------


def test_socketio_handlers_work_end_to_end_with_redis_store(
    client: FlaskClient,
) -> None:
    original_store = get_store()
    fake_redis = FakeRedisClient()
    set_store(RedisRealtimeStore(fake_redis))

    try:
        res = client.post(
            "/api/auth/register",
            json={"username": "redis_user", "password": "password123"},
        )
        assert res.status_code == 201
        token = res.get_json()["token"]
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        user_id = int(me.get_json()["id"])

        board_res = client.post(
            "/api/boards",
            json={"name": "Redis Board"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert board_res.status_code == 201
        board_id = int(board_res.get_json()["id"])

        ws = socketio.test_client(app, auth={"token": token})
        assert ws.is_connected()
        eio_sid = cast("str", getattr(ws, "eio_sid"))
        sid = socketio.server.manager.sid_from_eio_sid(eio_sid, "/")
        assert isinstance(sid, str) and sid

        assert ws.emit("board:join", {"board_id": board_id}, callback=True) == {
            "ok": True,
            "board_id": board_id,
        }
        sess = get_session(sid)
        assert sess is not None
        assert sess.user_id == user_id
        assert sess.board_id == board_id
        assert [u["user_id"] for u in get_board_presence(board_id)] == [user_id]

        assert evict_user_from_board(user_id, board_id) is True
        assert get_board_presence(board_id) == []
        evicted_sess = get_session(sid)
        assert evicted_sess is not None and evicted_sess.board_id is None

        ws.disconnect()
        assert get_session(sid) is None
    finally:
        set_store(original_store)
