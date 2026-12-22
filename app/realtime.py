"""Realtime fan-out.

Every event goes to two places:
  1. an in-process hub, served at  WS /api/v1/ws/{channel}  and  GET /api/v1/sse/{channel}
     (works with no Supabase, and is the polling fallback's source of truth), and
  2. Supabase Realtime broadcast, when SUPABASE_URL and the service key are set, so the
     Next.js app can subscribe with supabase-js: supabase.channel('party:<id>').on('broadcast', ...)

Channels (from the plan): party:{id}, window:{id}, deal:{id}, zone:{id}:feed
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

import httpx

from app.clock import clock
from app.config import settings

log = logging.getLogger("campusloop.realtime")


class Hub:
    """Subscribers live on the event loop; publishers may be sync endpoints running in the
    thread pool, so delivery goes through loop.call_soon_threadsafe."""

    def __init__(self):
        self.subscribers: dict[str, dict[asyncio.Queue, asyncio.AbstractEventLoop]] = defaultdict(dict)
        self.last: dict[str, dict] = {}

    def subscribe(self, channel: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self.subscribers[channel][q] = asyncio.get_running_loop()
        return q

    def unsubscribe(self, channel: str, q: asyncio.Queue):
        self.subscribers[channel].pop(q, None)

    @staticmethod
    def _put(q: asyncio.Queue, msg: dict):
        try:
            q.put_nowait(msg)
        except asyncio.QueueFull:
            pass

    def publish_local(self, channel: str, msg: dict):
        self.last[channel] = msg
        for q, loop in list(self.subscribers.get(channel, {}).items()):
            try:
                loop.call_soon_threadsafe(self._put, q, msg)
            except RuntimeError:  # loop closed
                self.subscribers[channel].pop(q, None)


hub = Hub()


def publish(channel: str, event: str, payload: dict[str, Any]):
    """Fire-and-forget publish. Safe to call from sync code inside a request."""
    msg = {"channel": channel, "event": event, "payload": payload, "at": clock.now().isoformat()}
    hub.publish_local(channel, msg)
    if settings.supabase_url and settings.supabase_service_role_key:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_supabase_broadcast(channel, event, msg))
        except RuntimeError:
            _supabase_broadcast_sync(channel, event, msg)


def _body(channel, event, msg):
    return {"messages": [{"topic": channel, "event": event, "payload": json.loads(json.dumps(msg, default=str))}]}


def _headers():
    k = settings.supabase_service_role_key
    return {"apikey": k, "Authorization": f"Bearer {k}", "Content-Type": "application/json"}


async def _supabase_broadcast(channel, event, msg):
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            await c.post(f"{settings.supabase_url}/realtime/v1/api/broadcast", headers=_headers(),
                         json=_body(channel, event, msg))
    except Exception as e:  # noqa: BLE001
        log.debug("supabase broadcast failed: %s", e)


def _supabase_broadcast_sync(channel, event, msg):
    try:
        httpx.post(f"{settings.supabase_url}/realtime/v1/api/broadcast", headers=_headers(),
                   json=_body(channel, event, msg), timeout=3)
    except Exception as e:  # noqa: BLE001
        log.debug("supabase broadcast failed: %s", e)
