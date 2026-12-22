"""Realtime: WebSocket and Server-Sent Events from the in-process hub (Supabase Realtime
broadcast carries the same events when configured)."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse

from app.realtime import hub

router = APIRouter(tags=["realtime"])


@router.websocket("/ws/{channel}")
async def ws(websocket: WebSocket, channel: str):
    """e.g. /api/v1/ws/party:<id>, window:<id>, deal:<id>, zone:<id>:feed, user:<id>"""
    await websocket.accept()
    q = hub.subscribe(channel)
    if channel in hub.last:
        await websocket.send_json(hub.last[channel])
    try:
        while True:
            msg = await q.get()
            await websocket.send_json(json.loads(json.dumps(msg, default=str)))
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(channel, q)


@router.get("/sse/{channel}")
async def sse(channel: str):
    """Server-sent events for a channel (alternative to the WebSocket)."""
    async def gen():
        q = hub.subscribe(channel)
        try:
            if channel in hub.last:
                yield f"data: {json.dumps(hub.last[channel], default=str)}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), 15)
                    yield f"data: {json.dumps(msg, default=str)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            hub.unsubscribe(channel, q)
    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/realtime/{channel}/last")
def last(channel: str):
    """Polling fallback (every 3 s) when realtime lags."""
    return hub.last.get(channel) or {}
