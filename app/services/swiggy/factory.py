"""SWIGGY_MODE picks the client:
  live                -> LiveSwiggyClient only
  mock                -> MockSwiggyClient only
  live_with_fallback  -> try live with a 4 s timeout, fall back to mock on any error (demo default)

SafeSwiggy also caches read calls for 10 minutes in the mcp_cache table and keeps
place_food_order behind ALLOW_REAL_ORDERS (off in every deployed environment).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from app.clock import clock, to_ist
from app.config import settings
from app.models import Hostel, McpCache, User
from app.services.swiggy import oauth
from app.services.swiggy.base import (SwiggyAuthRequired, SwiggyClient, SwiggyError, norm_menu, norm_orders,
                                      norm_restaurants)
from app.services.swiggy.live import LiveSwiggyClient
from app.services.swiggy.mock import MockSwiggyClient

log = logging.getLogger("campusloop.swiggy")
CACHED = {"search_restaurants", "get_restaurant_menu", "search_menu", "fetch_food_coupons"}


class SafeSwiggy:
    def __init__(self, db: Session, live: SwiggyClient | None, mock: MockSwiggyClient, mode: str):
        self.db, self.live, self.mock, self.mode = db, live, mock, mode
        self.last_source = "mock"

    async def _call(self, tool: str, *args, cache: bool | None = None, **kwargs) -> dict:
        cache = tool in CACHED if cache is None else cache
        key = None
        if cache:
            key = "swg:" + hashlib.sha1(json.dumps([tool, args, kwargs], sort_keys=True, default=str).encode()).hexdigest()
            row = self.db.get(McpCache, key)
            if row and clock.now() - to_ist(row.created_at) < timedelta(seconds=settings.swiggy_cache_ttl_s):
                self.last_source = row.value.get("_source", "cache")
                return row.value["data"]
        result, source = None, "mock"
        if self.mode in ("live", "live_with_fallback") and self.live is not None:
            try:
                result = await asyncio.wait_for(getattr(self.live, tool)(*args, **kwargs), settings.swiggy_timeout_s)
                source = "live"
            except Exception as e:  # noqa: BLE001
                if self.mode == "live":
                    raise
                log.warning("Swiggy live %s failed (%s: %s); serving mock", tool, type(e).__name__, e)
        elif self.mode == "live" and self.live is None:
            raise SwiggyAuthRequired("Swiggy login needed")
        if result is None:
            result = await getattr(self.mock, tool)(*args, **kwargs)
        self.last_source = source
        if cache and key:
            row = self.db.get(McpCache, key)
            val = {"data": result, "_source": source}
            if row:
                row.value, row.created_at = val, clock.now()
            else:
                self.db.add(McpCache(key=key, value=val))
            self.db.commit()
        return result

    # raw tool passthroughs (used by the agent's tool router)
    def __getattr__(self, tool):
        if tool.startswith("_"):
            raise AttributeError(tool)

        async def run(*args, **kwargs):
            return await self._call(tool, *args, **kwargs)
        return run

    # ------------------------------------------------------------ helpers
    async def address_id(self, user: User) -> str:
        if user.swiggy_address_id:
            return user.swiggy_address_id
        res = await self._call("get_addresses", cache=False)
        aid = (res.get("resolution") or {}).get("defaultAddressId") or (res.get("addresses") or [{}])[0].get("id")
        return aid or f"addr_{user.id}"

    async def restaurants(self, address_id: str, query: str) -> list[dict]:
        return norm_restaurants(await self._call("search_restaurants", address_id, query))

    async def menu(self, address_id: str, restaurant_swiggy_id: str) -> list[dict]:
        return norm_menu(await self._call("get_restaurant_menu", address_id, restaurant_swiggy_id))

    async def history(self) -> list[dict]:
        return norm_orders(await self._call("get_food_orders", cache=False))

    async def place_food_order(self, address_id: str, payment_method: str = "Cash", real: bool = False) -> dict:
        """Real orders need BOTH the ALLOW_REAL_ORDERS setting and an explicit per-party flag."""
        if settings.allow_real_orders and real and self.live is not None:
            return {**(await self.live.place_food_order(address_id, payment_method)), "simulated": False}
        cart = await self._call("get_food_cart", address_id, "", cache=False)
        res = await self.mock.place_food_order(address_id, payment_method) if self.last_source == "mock" else {
            "orderId": f"SIM-{hashlib.sha1(json.dumps(cart, default=str).encode()).hexdigest()[:10].upper()}"}
        return {**res, "simulated": True}


async def get_swiggy(db: Session, user: User | None) -> SafeSwiggy:
    hostel = None
    if user and user.hostel_id:
        h = db.get(Hostel, user.hostel_id)
        hostel = (h.lat, h.lng) if h else None
    mock = MockSwiggyClient(user.id if user else None, hostel)
    live = None
    if settings.swiggy_mode != "mock" and user is not None:
        try:
            token = await oauth.access_token(db, user)
            live = LiveSwiggyClient(token) if token else None
        except (SwiggyAuthRequired, SwiggyError):
            live = None
    return SafeSwiggy(db, live, mock, settings.swiggy_mode)
