"""Realtime delivery.

Each API process keeps the WebSocket connections of its users. Events are published to a
Redis channel so they reach the right sockets whichever process (API or worker) emits them.
Presence is tracked in Redis with expiring per-connection entries (multi-tab safe).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import WebSocket

from app.core.redis import get_redis

log = logging.getLogger(__name__)

CHANNEL = "rt:events"
PRESENCE_TTL = 70  # seconds; browsers ping every 25s


def json_default(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"not serialisable: {type(value).__name__}")


def dumps(value: Any) -> str:
    return json.dumps(value, default=json_default, separators=(",", ":"))


class Connection:
    """One WebSocket. Sends go through a queue so concurrent emitters never interleave."""

    def __init__(self, user_id: str, ws: WebSocket) -> None:
        self.id = uuid.uuid4().hex
        self.user_id = user_id
        self.ws = ws
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=500)
        self.writer: asyncio.Task | None = None

    async def run_writer(self) -> None:
        try:
            while True:
                text = await self.queue.get()
                await self.ws.send_text(text)
        except asyncio.CancelledError:
            raise
        except Exception:  # socket closed under us
            return

    def push(self, text: str) -> None:
        try:
            self.queue.put_nowait(text)
        except asyncio.QueueFull:
            log.warning("realtime queue full; dropping event for user %s", self.user_id)


class Hub:
    def __init__(self) -> None:
        self._conns: dict[str, set[Connection]] = defaultdict(set)
        self._listener: asyncio.Task | None = None

    def register(self, user_id: str, ws: WebSocket) -> Connection:
        conn = Connection(user_id, ws)
        self._conns[user_id].add(conn)
        conn.writer = asyncio.create_task(conn.run_writer())
        return conn

    def unregister(self, conn: Connection) -> None:
        conns = self._conns.get(conn.user_id)
        if conns is not None:
            conns.discard(conn)
            if not conns:
                self._conns.pop(conn.user_id, None)
        if conn.writer:
            conn.writer.cancel()

    def deliver(self, targets: Iterable[str], text: str) -> None:
        for uid in targets:
            for conn in list(self._conns.get(uid, ())):
                conn.push(text)

    async def start(self) -> None:
        if self._listener is None:
            self._listener = asyncio.create_task(self._listen())

    async def stop(self) -> None:
        if self._listener is not None:
            self._listener.cancel()
            try:
                await self._listener
            except (asyncio.CancelledError, Exception):
                pass
            self._listener = None

    async def _listen(self) -> None:
        while True:
            pubsub = None
            try:
                pubsub = get_redis().pubsub()
                await pubsub.subscribe(CHANNEL)
                async for msg in pubsub.listen():
                    if msg.get("type") != "message":
                        continue
                    try:
                        payload = json.loads(msg["data"])
                        self.deliver(payload["to"], dumps(payload["event"]))
                    except Exception:
                        log.exception("bad realtime payload")
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("realtime listener error; reconnecting")
                await asyncio.sleep(1)
            finally:
                if pubsub is not None:
                    try:
                        await pubsub.aclose()
                    except Exception:
                        pass


hub = Hub()


async def publish(user_ids: Iterable[Any], event_type: str, data: Any = None) -> None:
    targets = sorted({str(u) for u in user_ids if u})
    if not targets:
        return
    event: dict[str, Any] = {"type": event_type}
    if data is not None:
        event["data"] = data
    try:
        await get_redis().publish(CHANNEL, dumps({"to": targets, "event": event}))
    except Exception:
        log.exception("realtime publish failed (%s)", event_type)


def publish_after_commit(db: Any, user_ids: Iterable[Any], event_type: str, data: Any = None) -> None:
    """Emit once the current transaction commits, so receivers can read the new state."""
    from app.core.database import after_commit

    targets = [u for u in user_ids if u]

    async def _send() -> None:
        await publish(targets, event_type, data)

    after_commit(db, _send)


# ---------------------------------------------------------------- presence
def _presence_key(user_id: Any) -> str:
    return f"presence:{user_id}"


async def is_online(user_id: Any) -> bool:
    redis = get_redis()
    key = _presence_key(user_id)
    await redis.zremrangebyscore(key, 0, time.time())
    return (await redis.zcard(key)) > 0


async def online_map(user_ids: Iterable[Any]) -> dict[str, bool]:
    ids = [str(u) for u in {str(u) for u in user_ids if u}]
    if not ids:
        return {}
    redis = get_redis()
    now = time.time()
    async with redis.pipeline(transaction=False) as pipe:
        for uid in ids:
            pipe.zcount(_presence_key(uid), now, "+inf")
        counts = await pipe.execute()
    return {uid: bool(c) for uid, c in zip(ids, counts)}


async def presence_connect(user_id: str, conn_id: str) -> bool:
    """Register a connection. Returns True if the user just came online."""
    was_online = await is_online(user_id)
    redis = get_redis()
    key = _presence_key(user_id)
    await redis.zadd(key, {conn_id: time.time() + PRESENCE_TTL})
    await redis.expire(key, PRESENCE_TTL * 2)
    return not was_online


async def presence_heartbeat(user_id: str, conn_id: str) -> None:
    redis = get_redis()
    key = _presence_key(user_id)
    await redis.zadd(key, {conn_id: time.time() + PRESENCE_TTL})
    await redis.expire(key, PRESENCE_TTL * 2)


async def presence_disconnect(user_id: str, conn_id: str) -> bool:
    """Remove a connection. Returns True if the user is now offline."""
    await get_redis().zrem(_presence_key(user_id), conn_id)
    return not await is_online(user_id)
