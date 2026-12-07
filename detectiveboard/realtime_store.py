"""Pluggable storage backends for Socket.IO realtime session and presence state.

Provides:
- :class:`InMemoryRealtimeStore`: process-local dict store (default for
  single-worker deployments when ``REDIS_URL`` is unset).
- :class:`RedisRealtimeStore`: Redis-backed store using hashes and sets with
  per-session TTLs and lazy stale-sid pruning so multiple workers share
  session, presence, and eviction state when ``REDIS_URL`` is configured.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

DEFAULT_REDIS_KEY_PREFIX = "detectiveboard:rt"
DEFAULT_SESSION_TTL_SECONDS = 24 * 60 * 60


@dataclass
class ClientSession:
    """State associated with an authenticated Socket.IO sid."""

    sid: str
    user_id: int
    username: str
    board_id: int | None = None


@runtime_checkable
class RealtimeStateStore(Protocol):
    """Abstract interface for storing active Socket.IO client sessions."""

    def add_session(self, session: ClientSession) -> None: ...

    def get_session(self, sid: str) -> ClientSession | None: ...

    def remove_session(self, sid: str) -> ClientSession | None: ...

    def set_session_board(
        self, sid: str, board_id: int | None
    ) -> ClientSession | None: ...

    def get_board_sessions(self, board_id: int) -> list[ClientSession]: ...

    def get_user_sids(self, user_id: int) -> list[str]: ...

    def user_has_session_on_board(self, user_id: int, board_id: int) -> bool: ...

    def evict_user_from_board(
        self, user_id: int, board_id: int
    ) -> list[ClientSession]: ...

    def evict_board(self, board_id: int) -> list[ClientSession]: ...

    def clear(self) -> None: ...


class RedisClientProtocol(Protocol):
    """Minimal subset of the ``redis.Redis`` client API used by ``RedisRealtimeStore``."""

    def hset(self, name: str, mapping: dict[str, str]) -> object: ...

    def hgetall(self, name: str) -> dict[object, object]: ...

    def expire(self, name: str, time: int) -> object: ...

    def delete(self, *names: str) -> object: ...

    def sadd(self, name: str, *values: str) -> object: ...

    def srem(self, name: str, *values: str) -> object: ...

    def smembers(self, name: str) -> set[object]: ...


def _decode(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


class InMemoryRealtimeStore:
    """Process-local realtime session store for single-worker deployments."""

    def __init__(self) -> None:
        self._sessions: dict[str, ClientSession] = {}

    def add_session(self, session: ClientSession) -> None:
        self._sessions[session.sid] = session

    def get_session(self, sid: str) -> ClientSession | None:
        return self._sessions.get(sid)

    def remove_session(self, sid: str) -> ClientSession | None:
        return self._sessions.pop(sid, None)

    def set_session_board(
        self, sid: str, board_id: int | None
    ) -> ClientSession | None:
        sess = self._sessions.get(sid)
        if sess is None:
            return None
        sess.board_id = board_id
        return sess

    def get_board_sessions(self, board_id: int) -> list[ClientSession]:
        return [s for s in self._sessions.values() if s.board_id == board_id]

    def get_user_sids(self, user_id: int) -> list[str]:
        return [sid for sid, s in self._sessions.items() if s.user_id == user_id]

    def user_has_session_on_board(self, user_id: int, board_id: int) -> bool:
        return any(
            s.user_id == user_id and s.board_id == board_id
            for s in self._sessions.values()
        )

    def evict_user_from_board(
        self, user_id: int, board_id: int
    ) -> list[ClientSession]:
        evicted: list[ClientSession] = []
        for sess in list(self._sessions.values()):
            if sess.user_id == user_id and sess.board_id == board_id:
                sess.board_id = None
                evicted.append(sess)
        return evicted

    def evict_board(self, board_id: int) -> list[ClientSession]:
        evicted: list[ClientSession] = []
        for sess in list(self._sessions.values()):
            if sess.board_id == board_id:
                sess.board_id = None
                evicted.append(sess)
        return evicted

    def clear(self) -> None:
        self._sessions.clear()


class RedisRealtimeStore:
    """Redis-backed realtime session store for multi-worker deployments.

    Key layout (under ``key_prefix``):
    - ``{prefix}:session:{sid}`` (Hash): ``sid``, ``user_id``, ``username``, ``board_id``
    - ``{prefix}:board:{board_id}:sids`` (Set): active sids currently viewing ``board_id``
    - ``{prefix}:user:{user_id}:sids`` (Set): active sids belonging to ``user_id``
    - ``{prefix}:sids`` (Set): index of all registered sids

    Session hashes carry an optional TTL (default 24h, refreshed on join/leave)
    so crashed workers do not leak presence indefinitely; stale sids are lazily
    pruned from board and user index sets on read.
    """

    def __init__(
        self,
        client: RedisClientProtocol,
        *,
        key_prefix: str = DEFAULT_REDIS_KEY_PREFIX,
        session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
    ) -> None:
        self._client = client
        self._prefix = key_prefix.rstrip(":")
        self._ttl = session_ttl_seconds

    def _session_key(self, sid: str) -> str:
        return f"{self._prefix}:session:{sid}"

    def _board_key(self, board_id: int) -> str:
        return f"{self._prefix}:board:{board_id}:sids"

    def _user_key(self, user_id: int) -> str:
        return f"{self._prefix}:user:{user_id}:sids"

    def _all_sids_key(self) -> str:
        return f"{self._prefix}:sids"

    def add_session(self, session: ClientSession) -> None:
        existing = self.get_session(session.sid)
        if existing is not None:
            if existing.user_id != session.user_id:
                self._client.srem(self._user_key(existing.user_id), session.sid)
            if existing.board_id is not None and existing.board_id != session.board_id:
                self._client.srem(self._board_key(existing.board_id), session.sid)

        skey = self._session_key(session.sid)
        self._client.hset(
            skey,
            mapping={
                "sid": session.sid,
                "user_id": str(session.user_id),
                "username": session.username,
                "board_id": "" if session.board_id is None else str(session.board_id),
            },
        )
        if self._ttl > 0:
            self._client.expire(skey, self._ttl)

        self._client.sadd(self._user_key(session.user_id), session.sid)
        if session.board_id is not None:
            self._client.sadd(self._board_key(session.board_id), session.sid)
        self._client.sadd(self._all_sids_key(), session.sid)

    def get_session(self, sid: str) -> ClientSession | None:
        raw = self._client.hgetall(self._session_key(sid))
        if not raw:
            return None
        decoded = {_decode(k): _decode(v) for k, v in raw.items()}
        raw_uid = decoded.get("user_id")
        if raw_uid is None:
            return None
        try:
            user_id = int(raw_uid)
        except ValueError:
            return None
        raw_bid = decoded.get("board_id", "")
        board_id: int | None = None
        if raw_bid:
            try:
                board_id = int(raw_bid)
            except ValueError:
                board_id = None
        return ClientSession(
            sid=decoded.get("sid", sid),
            user_id=user_id,
            username=decoded.get("username", ""),
            board_id=board_id,
        )

    def remove_session(self, sid: str) -> ClientSession | None:
        sess = self.get_session(sid)
        self._client.delete(self._session_key(sid))
        self._client.srem(self._all_sids_key(), sid)
        if sess is not None:
            self._client.srem(self._user_key(sess.user_id), sid)
            if sess.board_id is not None:
                self._client.srem(self._board_key(sess.board_id), sid)
        return sess

    def set_session_board(
        self, sid: str, board_id: int | None
    ) -> ClientSession | None:
        sess = self.get_session(sid)
        if sess is None:
            return None
        old_board_id = sess.board_id
        if old_board_id is not None and old_board_id != board_id:
            self._client.srem(self._board_key(old_board_id), sid)
        if board_id is not None:
            self._client.sadd(self._board_key(board_id), sid)

        skey = self._session_key(sid)
        self._client.hset(
            skey,
            mapping={"board_id": "" if board_id is None else str(board_id)},
        )
        if self._ttl > 0:
            self._client.expire(skey, self._ttl)

        sess.board_id = board_id
        return sess

    def get_board_sessions(self, board_id: int) -> list[ClientSession]:
        bkey = self._board_key(board_id)
        raw_sids = self._client.smembers(bkey)
        sessions: list[ClientSession] = []
        for raw_sid in raw_sids:
            sid = _decode(raw_sid)
            sess = self.get_session(sid)
            if sess is None or sess.board_id != board_id:
                self._client.srem(bkey, sid)
                continue
            sessions.append(sess)
        return sessions

    def get_user_sids(self, user_id: int) -> list[str]:
        ukey = self._user_key(user_id)
        raw_sids = self._client.smembers(ukey)
        active: list[str] = []
        for raw_sid in raw_sids:
            sid = _decode(raw_sid)
            sess = self.get_session(sid)
            if sess is None or sess.user_id != user_id:
                self._client.srem(ukey, sid)
                continue
            active.append(sid)
        return active

    def user_has_session_on_board(self, user_id: int, board_id: int) -> bool:
        return any(s.user_id == user_id for s in self.get_board_sessions(board_id))

    def evict_user_from_board(
        self, user_id: int, board_id: int
    ) -> list[ClientSession]:
        evicted: list[ClientSession] = []
        for sess in self.get_board_sessions(board_id):
            if sess.user_id == user_id:
                updated = self.set_session_board(sess.sid, None)
                if updated is not None:
                    evicted.append(updated)
        return evicted

    def evict_board(self, board_id: int) -> list[ClientSession]:
        evicted: list[ClientSession] = []
        for sess in self.get_board_sessions(board_id):
            updated = self.set_session_board(sess.sid, None)
            if updated is not None:
                evicted.append(updated)
        self._client.delete(self._board_key(board_id))
        return evicted

    def clear(self) -> None:
        all_key = self._all_sids_key()
        for raw_sid in list(self._client.smembers(all_key)):
            self.remove_session(_decode(raw_sid))
        self._client.delete(all_key)


def create_redis_store(
    redis_url: str,
    *,
    key_prefix: str = DEFAULT_REDIS_KEY_PREFIX,
    session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
) -> RedisRealtimeStore:
    """Create a :class:`RedisRealtimeStore` connected to ``redis_url``.

    Raises ``RuntimeError`` with an actionable message if the optional
    ``redis`` package is not installed.
    """
    try:
        import redis  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "REDIS_URL is configured, but the 'redis' package is not installed. "
            "Install it (e.g. `uv add redis`) before enabling multi-worker Redis scaling."
        ) from exc

    client: RedisClientProtocol = redis.from_url(redis_url, decode_responses=True)
    return RedisRealtimeStore(
        client,
        key_prefix=key_prefix,
        session_ttl_seconds=session_ttl_seconds,
    )
